# -*- coding: utf-8 -*-
"""Pruebas básicas sin conexión, con un mar inventado: python -m unittest pruebas"""
import datetime as dt, os, tempfile, unittest
from unittest import mock
import numpy as np
from PIL import Image
import animales_marinos as am
import armar_cuaderno


class Pruebas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enc = am.Encuadre(-60, 40, 8000, 540, 960)
        cls.mar = np.ones((960, 540), bool)
        cls.mar[400:420, :430] = False                      # península: solo se pasa por la derecha
        cls.mar[700:740, 100:140] = False                   # isla
        cls.red = am.Mar(cls.mar, cls.enc)

    def en_mar(self, P):
        x = np.clip(P[..., 0].astype(int), 0, 539); y = np.clip(P[..., 1].astype(int), 0, 959)
        return self.mar[y, x].all()

    def test_el_camino_rodea_la_tierra(self):
        a, b = self.red.nodo([[100, 300], [100, 600]]); self.red.calcular(np.array([a]))
        c = self.red.camino(a, b, 200)
        self.assertGreater(c[:, 0].max(), 425)
        self.assertGreater(self.red.dist[int(a)][b], 650)

    def test_reparto_en_el_mar_y_ciclo(self):
        r = np.random.default_rng(0); F = []
        for k in range(52):
            y = 250 if 20 <= k < 40 else 650
            lo, la = self.enc.px_a_lonlat(r.normal(250, 40, 30), r.normal(y, 30, 30)); F += [(a, o, k, 5) for a, o in zip(la, lo)]
        F = np.array(F); d = {"lat": F[:, 0], "lon": F[:, 1], "sem": F[:, 2].astype(int), "n": F[:, 3]}
        D = am.densidades_semanales(d, self.enc, mar=self.mar, corregir=False)
        T = am.trayectorias(D, self.red, self.mar, n=200)
        self.assertTrue(self.en_mar(T["pos"]))
        np.testing.assert_allclose(am.posicion_en(T, 0)[0], am.posicion_en(T, 52)[0], atol=1e-3)
        self.assertLess(np.abs(np.diff(T["pos"], axis=0)).max(), 200)

    def test_ballena_pasa_por_sus_avistamientos(self):
        lo, la = self.enc.px_a_lonlat(np.array([250., 250.]), np.array([650., 250.]))
        b = [{"nombre": "Prueba", "rd": [40, la[0], lo[0]], "norte": [[200, la[1], lo[1]]], "n": 2}]
        P = am.rutas_ballenas(b, self.enc, self.red, self.mar)["pos"][:, 0]
        for dia, y in ((40, 650), (200, 250)):
            self.assertLess(abs(P[int(dia / 365 * am.K), 1] - y), 60)
        self.assertTrue(self.en_mar(P))

    def test_tortuga_sin_saltos_ni_huecos(self):
        d0 = dt.date(2010, 1, 1).toordinal()
        lo, la = self.enc.px_a_lonlat(np.linspace(200, 300, 11), np.full(11, 600.))
        dias = [d0 + 5 * i for i in range(6)] + [d0 + 100 + 5 * i for i in range(5)]
        T = am.rutas_tortugas([{"nombre": "", "puntos": [list(q) for q in zip(dias, la, lo)]}], self.enc, self.mar)
        v = T["vis"][:, 0]; self.assertEqual(v[int(60 / 365 * am.K)], 0); self.assertGreater(v[int(12 / 365 * am.K)], 0.9)
        p = np.array([[0, 18, -70], [1, 40, -30], [2, 18.1, -70]], float)
        self.assertEqual(len(am._sin_saltos(p)), 2)

    def test_gbif_incompleto_no_se_guarda(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(am, "_teselas_semana", side_effect=RuntimeError("caído")):
            with self.assertRaises(RuntimeError):
                am._descargar_semanas({}, os.path.join(t, "x.npz"), None, "prueba")
            self.assertEqual(os.listdir(t), [])

    def test_ffmpeg_que_falla_da_error(self):
        T = {"pos": np.full((am.K, 5, 2), 100, np.float32), "ini": 0}
        with self.assertRaises(RuntimeError):
            am.render_video(T, self.enc, np.zeros((960, 540, 3), np.float32), Image.new("RGBA", (540, 960)), "/no/existe/x.mp4", segundos=0.2)

    def test_cuaderno_al_dia(self):
        self.assertEqual(armar_cuaderno.main(revisar=True), 0)


if __name__ == "__main__":
    unittest.main()
