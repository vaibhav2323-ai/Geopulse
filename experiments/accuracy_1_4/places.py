"""Windows of 3 km for the accuracy studies of 1.4. name: (lon, lat, kind, half). Fixed before any image was read."""
WATER = {
    # new or refilled reservoirs, falling lakes, flood plains, stable lakes and coasts, spread over the climates; alternating halves
    "ilisu": (41.85, 37.55, "water", "dev"), "poyang": (116.15, 29.10, "water", "dev"), "salton": (-115.95, 33.42, "water", "dev"), "barotse": (23.10, -15.30, "water", "dev"),
    "powell": (-110.70, 37.32, "water", "dev"), "moxos": (-65.20, -13.90, "water", "dev"), "kaleshwaram": (79.92, 18.70, "water", "dev"), "constance": (9.35, 47.63, "water", "dev"),
    "logone": (15.10, 10.90, "water", "dev"), "vaal": (28.25, -26.95, "water", "dev"), "chilika": (85.25, 19.60, "water", "dev"), "biebrza": (22.60, 53.30, "water", "dev"),
    "dongting": (112.80, 29.10, "water", "test"), "baihetan": (102.90, 27.15, "water", "test"), "great_salt": (-112.25, 41.05, "water", "test"), "sudd": (30.55, 8.20, "water", "test"),
    "llanos": (-69.30, 7.60, "water", "test"), "polavaram": (81.55, 17.40, "water", "test"), "shasta": (-122.30, 40.78, "water", "test"), "victoria_gulf": (34.60, -0.20, "water", "test"),
    "hadejia": (10.30, 12.60, "water", "test"), "kafue": (27.60, -15.65, "water", "test"), "kakadu": (132.45, -12.75, "water", "test"), "tisza": (20.70, 47.55, "water", "test"),
    "mar_chiquita": (-62.95, -30.65, "water", "test"), "urmia": (45.35, 37.30, "water", "test"), "hume": (147.15, -36.10, "water", "test"), "paraiba": (-45.50, -23.35, "water", "test"),
    "ganges_delta": (90.50, 23.45, "water", "test"), "volta": (0.10, 7.60, "water", "test"), "mekong": (105.20, 10.75, "water", "test"), "ladoga": (30.95, 60.20, "water", "test"),
}
PLANTS = {
    "acre": (-67.60, -9.95, "forest", "test"), "papua": (140.45, -6.60, "forest", "test"), "finland": (27.20, 62.60, "forest", "test"), "alabama": (-87.40, 32.40, "forest", "test"),
    "laos": (102.20, 20.10, "forest", "test"), "gabon": (11.40, -0.60, "forest", "test"), "harz": (10.65, 51.75, "forest", "test"), "washington": (-123.30, 46.80, "forest", "test"),
    "illinois": (-88.90, 40.30, "crop", "test"), "gujarat": (72.60, 22.60, "crop", "test"), "poland": (17.60, 52.40, "crop", "test"), "shandong": (116.60, 36.30, "crop", "test"),
    "rio_grande": (-53.50, -28.40, "crop", "test"), "ethiopia": (39.10, 8.60, "crop", "test"),
    "sahel": (-1.50, 14.40, "grass", "test"), "mongolia": (106.20, 47.20, "grass", "test"), "nebraska": (-101.50, 42.10, "grass", "test"), "queensland": (143.90, -23.00, "grass", "test"),
    "kenya": (37.10, -1.90, "grass", "test"), "patagonia": (-70.60, -46.50, "grass", "test"),
}
RADAR = {
    "nebraska_fields": (-97.90, 40.90, "crop", "test"), "haryana": (76.60, 29.60, "crop", "test"), "beauce": (1.70, 48.20, "crop", "test"), "hebei": (115.60, 37.70, "crop", "test"),
    "cordoba": (-62.90, -32.60, "crop", "test"), "kherson": (33.60, 47.60, "crop", "test"), "vidarbha": (77.60, 20.70, "crop", "test"), "saskatchewan": (-106.30, 50.90, "crop", "test"),
    "vienna": (16.37, 48.20, "city", "test"), "nagoya": (136.91, 35.16, "city", "test"), "gabon_forest": (12.60, -0.80, "forest", "test"), "black_forest": (8.30, 48.45, "forest", "test"),
}
