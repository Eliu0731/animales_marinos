# -*- coding: utf-8 -*-
"""Copia animales_marinos.py y panel_marinos.py dentro del cuaderno, para que no se desincronicen.
Uso: python armar_cuaderno.py            (actualiza el cuaderno)
     python armar_cuaderno.py --revisar  (solo dice si está al día)"""
import json, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))


def leer(n):
    with open(os.path.join(AQUI, n), encoding="utf-8") as f:
        return f.read()


def celdas():
    return {"%%writefile /content/animales_marinos.py": "%%writefile /content/animales_marinos.py\n" + leer("animales_marinos.py"),
            "#@title 3. Panel": leer("panel_marinos.py")}


def main(revisar=False):
    nb = json.loads(leer("animales_marinos.ipynb"))
    distintas = 0
    for inicio, nuevo in celdas().items():
        c = [c for c in nb["cells"] if "".join(c["source"]).startswith(inicio)]
        if len(c) != 1:
            raise SystemExit("No encuentro la celda «%s» en el cuaderno." % inicio)
        if "".join(c[0]["source"]).strip() != nuevo.strip():
            distintas += 1
            c[0]["source"] = nuevo.splitlines(True)
    if revisar:
        return distintas
    with open(os.path.join(AQUI, "animales_marinos.ipynb"), "w", encoding="utf-8") as f:
        json.dump(nb, f, ensure_ascii=False, indent=1); f.write("\n")
    return distintas


if __name__ == "__main__":
    n = main("--revisar" in sys.argv)
    print("Cuaderno al día." if n == 0 else "%d celdas %s." % (n, "distintas" if "--revisar" in sys.argv else "actualizadas"))
    sys.exit(1 if n and "--revisar" in sys.argv else 0)
