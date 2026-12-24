# Animales marinos de República Dominicana

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/animales_marinos/blob/main/animales_marinos.ipynb)

Mapa animado del viaje de la **ballena jorobada** y de cuatro **tortugas marinas**, semana a semana, con salida en MP4 (vertical u horizontal) o GIF.

![Ballena jorobada durante el año](ejemplos/ballena_jorobada.gif)

![Tortugas marinas](ejemplos/tortugas.jpg)

## Qué se ve

- **Blanco: individuos reales.**
  - *Ballenas:* las que se reconocieron por la foto de su cola en RD y también en el Atlántico norte (Happywhale). Los avistamientos son reales. El camino entre uno y otro **no se conoce**: se dibuja por mar, a unos 100 km por día y con la fecha de salida al azar dentro del tiempo libre.
  - *Tortugas:* animales con rastreador por satélite (OBIS-SEAMAP). Algunos proyectos solo publican la celda de 1° por la que pasó cada tortuga, así que esos trayectos son aproximados.
- **Color: el reparto de todos los avistamientos**, no rutas.
- Todos los años se juntan en uno solo.

## Datos en RD (1980–2025)

| Animal | Avistamientos en RD | Individuos reales en el mapa | ¿Alcanza? |
|---|---|---|---|
| Ballena jorobada | 5339 | 608 ballenas | Sí. Casi todo viene de dos campañas de fotos hechas en temporada, así que el gráfico por mes también refleja cuándo se salió a buscarlas |
| Tortuga verde | 39 | 42 tortugas, 2 cerca de RD | Poco |
| Tortuga carey | 16 | 53 tortugas, 17 cerca de RD | Poco en avistamientos; lo útil son los rastreadores |
| Tinglar | 6 | 11 tortugas, ninguna cerca de RD | No para RD; sirve para ver sus viajes por el Atlántico |
| Caguama | 0 | 164 tortugas, 2 cerca de RD | No para RD; sirve para ver sus viajes por el Atlántico |

## Cómo usarlo

1. Abre el cuaderno con el botón **Abrir en Colab**.
2. Corre las celdas 1, 2 y 3 en orden.
3. Elige el animal, los años, el formato y las capas (pueblos, picos, montañas, ríos, mares y sitios de ballenas). Haz la **vista previa** y luego **Generar video**.

## Cómo se calcula

- GBIF cuenta los avistamientos por lugar y semana del año. Los rastreadores no entran en ese conteo, porque un solo animal puede dar miles de posiciones.
- Cada celda se divide entre los avistamientos de cetáceos y tortugas marinas de esas semanas (dónde hay quien mire el mar). Los conteos entran como raíz cuadrada, para que una campaña intensa no borre lo demás. Se puede apagar en el panel.
- El paso de una semana a la siguiente es un transporte óptimo (Sinkhorn) con **distancias por mar**: los animales rodean la tierra. El video cierra el ciclo.
- Las alturas de los picos se leen del DEM Copernicus GLO-90.

## Fuentes

- Avistamientos e individuos: GBIF.org (Happywhale, YoNAH, OBIS-SEAMAP, iNaturalist y otros), CC0, CC BY y CC BY-NC según el registro.
- Fondo marino y relieve: Terrain Tiles en AWS (ETOPO1, GMTED y otros). Costas, fronteras y ríos: GSHHG. Contorno de RD: Natural Earth.
- Fotos: iNaturalist, con licencia abierta y crédito. Muchas son CC BY-NC (sin uso comercial).
- Anidación en RD: Revuelta et al. (2012), *Oryx*. Rutas de ballenas marcadas en el Banco de la Plata: Kennedy et al. (2013), *Canadian Journal of Zoology* 92: 9–18.

## Archivos

- `animales_marinos.py` y `panel_marinos.py`: el código. Después de cambiarlos, corre `python armar_cuaderno.py`.
- `pruebas.py`: pruebas sin conexión (`python -m unittest pruebas`).

## Licencia

El código tiene licencia [MIT](LICENSE). Los datos y las fotos conservan la suya: los registros de GBIF (también los de Happywhale y OBIS-SEAMAP) y las fotos de iNaturalist pueden ser CC BY-NC (sin uso comercial), así que revisa los créditos de cada video antes de usarlo con fines comerciales.

## Créditos

@elisaurysuárez
