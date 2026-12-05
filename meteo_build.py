#!/usr/bin/env python3
"""Météo shooting Lille : croise plusieurs modèles météo (via Open-Meteo)
et génère la page HTML avec les données intégrées.
Usage : python3 build.py sortie.html
"""
import json, math, subprocess, sys, time, statistics
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

LAT, LON, NOM = 50.6292, 3.0573, "Lille"
TZ = ZoneInfo("Europe/Paris")
MODELES = [
    ("meteofrance_seamless", "Météo-France", "AROME / ARPEGE"),
    ("ecmwf_ifs025", "ECMWF", "Centre européen"),
    ("icon_seamless", "DWD ICON", "Allemagne"),
    ("ukmo_seamless", "Met Office", "Royaume-Uni"),
    ("knmi_harmonie_arome_europe", "KNMI Harmonie", "Pays-Bas"),
    ("gfs_seamless", "NOAA GFS", "États-Unis"),
]
# Secours : prévisions d'ensemble si Open-Meteo refuse la requête habituelle (limite quotidienne de l'adresse partagée)
ENSEMBLES = [("ecmwf_ifs025", "ECMWF ENS", "51 scénarios"), ("icon_seamless", "DWD ICON-EPS", "40 scénarios"),
             ("gfs_seamless", "NOAA GEFS", "31 scénarios")]
# Sources indépendantes d'Open-Meteo, gratuites, sans clé
EXTRAS = [("metno", "Yr", "MET Norway"), ("brightsky", "DWD MOSMIX", "via Bright Sky")]
UA = "MeteoShootingLille/1.0 https://www.photographe-entreprise-nord.fr"
KEYS = [m[0] for m in MODELES]
ENS = False
TOL = 0.0
VARS = ["temperature_2m", "precipitation", "cloud_cover", "wind_speed_10m", "wind_gusts_10m",
        "visibility", "weather_code"]
# visibility : absente chez Météo-France et ECMWF (Open-Meteo), weather_code : fourni par tous

# Seuils par défaut
PLUIE_MM = 0.2          # un modèle "voit de la pluie" à partir de 0,2 mm/h
RAFALE_ORANGE, RAFALE_ROUGE = 30, 40     # km/h
PLUIE_ORANGE, PLUIE_ROUGE = 0.25, 0.5    # part des modèles qui voient de la pluie
BROUILLARD_PART = 1 / 3                  # part des modèles qui voient du brouillard -> orange
VISI_BROUILLARD = 1000                   # m : un modèle "voit du brouillard" sous cette visibilité
COUVERT = 90                             # % de nuages (médiane) -> orange "ciel couvert"
PARFAIT_CL, PARFAIT_CLMAX = 15, 50       # % : médiane <= 15 et aucun modèle > 50 -> parfait
PARFAIT_RAFALE = 20                      # km/h


def get(url, essais=6, ua=None):
    r = None
    for i in range(essais):
        r = subprocess.run(["curl", "-sS", "-m", "60"] + (["-A", ua] if ua else []) + [url], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip()[:1] in "{[":
            d = json.loads(r.stdout)
            if isinstance(d, dict) and d.get("error"):
                raise RuntimeError("Open-Meteo : " + d.get("reason", "erreur"))
            return d
        if i < essais - 1:
            time.sleep(4 + 3 * i)
    raise RuntimeError("injoignable : " + (r.stderr if r else ""))


def lever_coucher(ds):
    """Lever et coucher (HH:MM) calculés, si Open-Meteo ne les fournit pas."""
    d0 = datetime.strptime(ds, "%Y-%m-%d").replace(tzinfo=TZ)
    sr = ss = None
    prev = sun_elev(d0) > -0.833
    for m in range(1, 24 * 60):
        up = sun_elev(d0 + timedelta(minutes=m)) > -0.833
        if up and not prev and sr is None:
            sr = m
        if prev and not up:
            ss = m
        prev = up
    sr, ss = sr or 0, ss or 24 * 60 - 1
    return f"{ds}T{sr // 60:02d}:{sr % 60:02d}", f"{ds}T{ss // 60:02d}:{ss % 60:02d}"


def ajoute_extras(H):
    """Ajoute Yr et DWD MOSMIX (Bright Sky) comme sources supplémentaires, alignées sur les heures d'Open-Meteo."""
    times = H["time"]
    idx = {t: i for i, t in enumerate(times)}
    N = len(times)
    loc = lambda iso: datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%dT%H:00")
    ok = []
    try:
        d = get(f"https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={LAT}&lon={LON}", 2, UA)
        s = {v: [None] * N for v in VARS}
        for e in d["properties"]["timeseries"]:
            nh, i = e["data"].get("next_1_hours"), idx.get(loc(e["time"]))
            if nh is None or i is None:
                continue
            x = e["data"]["instant"]["details"]
            s["temperature_2m"][i] = x.get("air_temperature")
            s["precipitation"][i] = nh["details"].get("precipitation_amount")
            s["cloud_cover"][i] = x.get("cloud_area_fraction")
            s["wind_speed_10m"][i] = x["wind_speed"] * 3.6 if x.get("wind_speed") is not None else None
            s["wind_gusts_10m"][i] = x["wind_speed_of_gust"] * 3.6 if x.get("wind_speed_of_gust") is not None else None
            s["weather_code"][i] = 45 if (x.get("fog_area_fraction") or 0) >= 50 else 0
        for v in VARS:
            H[f"{v}_metno"] = s[v]
        ok.append("metno")
    except Exception:
        pass
    try:
        a = times[0][:10]
        b = (datetime.strptime(times[-1][:10], "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        d = get(f"https://api.brightsky.dev/weather?lat={LAT}&lon={LON}&date={a}&last_date={b}&tz=Europe/Paris", 2)
        s = {v: [None] * N for v in VARS}
        for e in d.get("weather", []):
            i = idx.get(loc(e["timestamp"]))
            if i is None:
                continue
            s["temperature_2m"][i] = e.get("temperature")
            s["precipitation"][i] = e.get("precipitation")
            s["cloud_cover"][i] = e.get("cloud_cover")
            s["wind_speed_10m"][i] = e.get("wind_speed")
            s["wind_gusts_10m"][i] = e.get("wind_gust_speed")
            s["visibility"][i] = e.get("visibility")
            s["weather_code"][i] = 45 if e.get("condition") == "fog" else 0
        for v in VARS:
            H[f"{v}_brightsky"] = s[v]
        ok.append("brightsky")
    except Exception:
        pass
    return ok


def charge(base):
    """Prévisions horaires : Open-Meteo multi-modèles, sinon prévisions d'ensemble ; plus Yr et DWD MOSMIX."""
    global KEYS, ENS, TOL
    try:
        hd = get(base + "&hourly=" + ",".join(VARS) + "&models=" + ",".join(m[0] for m in MODELES))
        H, sources = hd["hourly"], list(MODELES)
        KEYS = [m[0] for m in MODELES]
    except RuntimeError:
        url = base.replace("api.open-meteo.com/v1/forecast", "ensemble-api.open-meteo.com/v1/ensemble").replace("forecast_days=16", "forecast_days=15")
        ed = get(url + "&hourly=" + ",".join(VARS) + "&models=" + ",".join(m[0] for m in ENSEMBLES))
        H = ed["hourly"]
        KEYS = [k[len("precipitation_"):] for k in H if k.startswith("precipitation_")]
        sources, ENS, TOL = list(ENSEMBLES), True, 0.10
    ok = ajoute_extras(H)
    KEYS = KEYS + ok
    return H, sources + [e for e in EXTRAS if e[0] in ok]


def sun_elev(dt):
    """Hauteur du soleil en degrés (formule NOAA) pour une date locale aware."""
    u = dt.astimezone(ZoneInfo("UTC"))
    n = u.timetuple().tm_yday
    h = u.hour + u.minute / 60
    g = 2 * math.pi / 365 * (n - 1 + (h - 12) / 24)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    de = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
          + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = h * 60 + eq + 4 * LON
    ha = math.radians(tst / 4 - 180)
    la = math.radians(LAT)
    cz = math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(ha)
    return 90 - math.degrees(math.acos(max(-1, min(1, cz))))


def med(v):
    return statistics.median(v) if v else None


BEAU = ("parfait", "vert")   # statuts considérés comme "beau temps"


def statut(rf, gust, fg, cl, clmax):
    """rf : part des modèles voyant de la pluie ; fg : part voyant du brouillard ;
    cl : nuages médians ; clmax : nuages du modèle le plus pessimiste."""
    if rf is None:
        return "na"
    g = gust or 0
    if rf >= PLUIE_ROUGE or g > RAFALE_ROUGE:
        return "rouge"
    if rf >= PLUIE_ORANGE or g > RAFALE_ORANGE or fg >= BROUILLARD_PART or cl >= COUVERT:
        return "orange"
    if rf <= TOL and fg <= TOL and g <= PARFAIT_RAFALE and cl <= PARFAIT_CL and clmax <= PARFAIT_CLMAX:
        return "parfait"
    return "vert"


def ciel(el, cl, fg):
    """Étiquette de ciel : ce que verra l'objectif."""
    if el is None or cl is None:
        return ""
    if fg >= BROUILLARD_PART:
        return "brouillard"
    if cl >= COUVERT:
        return "couvert"
    if el <= 7:
        return "doree"
    if cl < 40:
        return "soleil"
    if cl < 70:
        return "nuageux"
    return "voile"


def portrait(h):
    """Heure où un portrait est jouable sans lumière trop dure : ciel voilé/nuageux ou soleil bas."""
    return h["st"] in BEAU and (h["cl"] >= 50 or h["ci"] == "doree")


def causes(h):
    """Liste des raisons qui expliquent le verdict d'une heure : (code, gravité, texte).
    gravité : 2 = rend l'heure mauvaise, 1 = la rend moyenne, 0 = l'empêche d'être parfaite."""
    out = []
    n, g, cl, cmax = h["n"], h["gu"], h["cl"], h["cmax"]
    npl = round(h["rf"] * n)
    if h["rf"] >= PLUIE_ROUGE:
        out.append(("pluie", 2, f"pluie prévue par {npl} modèles sur {n} (mauvais dès la moitié)"))
    elif h["rf"] >= PLUIE_ORANGE:
        out.append(("pluie", 1, f"pluie possible : {npl} modèles sur {n} en prévoient"))
    if g > RAFALE_ROUGE:
        out.append(("vent", 2, f"rafales à {g} km/h (mauvais au-delà de {RAFALE_ROUGE})"))
    elif g > RAFALE_ORANGE:
        out.append(("vent", 1, f"rafales à {g} km/h (moyen au-delà de {RAFALE_ORANGE})"))
    if h["fg"] >= BROUILLARD_PART:
        out.append(("brouillard", 1, f"brouillard prévu par {h['nfg']} modèles sur {n}"))
    if cl >= COUVERT:
        out.append(("couvert", 1, f"ciel couvert à {cl} % (moyen à partir de {COUVERT} %)"))
    if not out and h["st"] == "vert":
        if npl:
            out.append(("pluie", 0, f"{npl} modèle sur {n} prévoit un peu de pluie"))
        if g > PARFAIT_RAFALE:
            out.append(("vent", 0, f"rafales à {g} km/h (parfait jusqu'à {PARFAIT_RAFALE})"))
        if h["fg"] > 0:
            out.append(("brouillard", 0, f"{h['nfg']} modèle sur {n} voit du brouillard"))
        if cl > PARFAIT_CL:
            out.append(("nuages", 0, f"nuages à {cl} % (parfait jusqu'à {PARFAIT_CL} %)"))
        elif cmax > PARFAIT_CLMAX:
            out.append(("incertain", 0, f"un modèle prévoit {cmax} % de nuages : couverture incertaine"))
    return out


NOMS_CAUSE = {"pluie": "pluie", "vent": "vent", "brouillard": "brouillard", "couvert": "ciel couvert", "nuages": "nuages"}


def plages(hs):
    """[7, 8, 9, 12] -> '7 h – 10 h, 12 h – 13 h'"""
    hs = sorted(set(hs))
    res, a = [], None
    for i, x in enumerate(hs):
        if a is None:
            a = x
        if i == len(hs) - 1 or hs[i + 1] != x + 1:
            res.append(f"{a} h – {x + 1} h")
            a = None
    return ", ".join(res)


def resume_causes(hs, st, tout="toute la journée"):
    """Phrase qui explique le verdict d'un groupe d'heures."""
    nb = {k: sum(h["st"] == k for h in hs) for k in ("parfait", "vert", "orange", "rouge")}
    toutes = {h["h"] for h in hs}

    def quand(lst):
        x = {h["h"] for h in lst}
        return tout if x == toutes else plages(x)

    par = {}
    for h in hs:
        for code, gv, _ in h.get("why", []):
            par.setdefault(code, []).append((gv, h))
    pb = st in ("rouge", "orange")
    items = []
    for code in ("pluie", "vent", "brouillard", "couvert", "nuages", "incertain"):
        lst = [(gv, h) for gv, h in par.get(code, []) if gv >= 1 or not pb]
        if not lst:
            continue
        hrs = [h for _, h in lst]
        g2 = [h for gv, h in lst if gv == 2]
        if code == "vent":
            lo, hi = min(h["gu"] for h in hrs), max(h["gu"] for h in hrs)
            txt = f"vent, rafales de {lo} à {hi} km/h" if lo != hi else f"vent, rafales à {hi} km/h"
            txt += f" ({quand(hrs)})"
            if g2 and len(g2) < len(hrs):
                txt += f", plus de {RAFALE_ROUGE} km/h ({plages([h['h'] for h in g2])})"
        elif code == "pluie":
            txt = ("pluie probable" if g2 else "pluie possible") if pb else "un peu de pluie possible"
            txt += f" ({quand(hrs)})"
        elif code == "brouillard":
            txt = f"brouillard possible ({quand(hrs)})"
        elif code == "couvert":
            txt = f"ciel couvert à {COUVERT} % ou plus ({quand(hrs)})"
        elif code == "nuages":
            txt = f"nuages au-delà de {PARFAIT_CL} % ({quand(hrs)})"
        else:
            txt = f"un modèle annonce un ciel chargé, prévision incertaine ({quand(hrs)})"
        items.append((max(gv for gv, _ in lst), len(hrs), txt))
    items.sort(key=lambda x: (-x[0], -x[1]))
    n = len(hs)
    compte = ", ".join(f"{nb[k]} h {lab if nb[k] > 1 else lab[:-1]}" for k, lab in (("rouge", "mauvaises"), ("orange", "moyennes"),
                                                       ("vert", "bonnes"), ("parfait", "parfaites")) if nb[k])
    if st == "parfait" and not items:
        return f"Aucun souci prévu ({compte})."
    if not items:
        return f"{compte}."
    if pb:
        return f"{cap(compte)}. En cause : " + " ; ".join(t for _, _, t in items) + "."
    return f"{cap(compte)}. Points faibles : " + " ; ".join(t for _, _, t in items) + "."


def cap(t):
    return t[:1].upper() + t[1:]

def agrege(heures, tout="toute la journée"):
    """Statut d'un groupe d'heures (demi-journée ou journée)."""
    hs = [h for h in heures if h["st"] != "na"]
    if not hs:
        return None
    nb = {s: sum(h["st"] == s for h in hs) for s in ("parfait", "vert", "orange", "rouge")}
    beau = nb["parfait"] + nb["vert"]
    if nb["parfait"] >= len(hs) / 2:
        st = "parfait"
    elif beau >= len(hs) / 2:
        st = "vert"
    elif nb["rouge"] >= len(hs) / 2:
        st = "rouge"
    else:
        st = "orange"
    # meilleure plage de beau temps continue
    best, cur = None, []
    for h in hs + [{"st": "fin"}]:
        if h["st"] in BEAU:
            cur.append(h)
        else:
            if cur and (best is None or len(cur) > len(best)):
                best = cur
            cur = []
    fg = max(h["fg"] for h in hs)
    return {
        "st": st, "np": nb["parfait"], "nv": beau, "n": len(hs),
        "rf": round(sum(h["rf"] for h in hs) / len(hs), 2),
        "fg": round(fg, 2),
        "cl": round(sum(h["cl"] for h in hs) / len(hs)),
        "gu": round(max(h["gu"] for h in hs)),
        "tmin": round(min(h["t"] for h in hs)), "tmax": round(max(h["t"] for h in hs)),
        "best": [best[0]["h"], best[-1]["h"] + 1] if best else None,
        "po": any(portrait(h) for h in hs),
        "conf": min((h["conf"] for h in hs), key=["faible", "moyenne", "bonne"].index),
        "why": resume_causes(hs, st, tout),
    }


def main(out):
    models = ",".join(m[0] for m in MODELES)
    base = f"https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}&timezone=Europe%2FParis&forecast_days=16"
    H, sources = charge(base)
    times = H["time"]
    try:
        dd = get(base + "&daily=sunrise,sunset", 2)["daily"]
        soleil = list(zip(dd["time"], dd["sunrise"], dd["sunset"]))
    except RuntimeError:
        jours = sorted({t[:10] for t in times})
        soleil = [(ds,) + lever_coucher(ds) for ds in jours]
    days = []
    for di, (ds, sr, ss) in enumerate(soleil):
        srm = int(sr[11:13]) * 60 + int(sr[14:16])
        ssm = int(ss[11:13]) * 60 + int(ss[14:16])
        hours = []
        for i, t in enumerate(times):
            if t[:10] != ds:
                continue
            hh = int(t[11:13])
            if not (hh * 60 < ssm and (hh + 1) * 60 > srm):
                continue
            per = {}
            for key in KEYS:
                vals = {v: H.get(f"{v}_{key}", [None] * len(times))[i] for v in VARS}
                if vals["precipitation"] is not None and vals["cloud_cover"] is not None:
                    per[key] = vals
            n = len(per)
            if n == 0:
                hours.append({"h": hh, "st": "na", "n": 0})
                continue
            pr = [p["precipitation"] for p in per.values()]
            cl = [p["cloud_cover"] for p in per.values()]
            gu = [p["wind_gusts_10m"] for p in per.values() if p["wind_gusts_10m"] is not None] or [0]
            ws = [p["wind_speed_10m"] for p in per.values() if p["wind_speed_10m"] is not None]
            te = [p["temperature_2m"] for p in per.values() if p["temperature_2m"] is not None]
            vi = [p["visibility"] for p in per.values() if p["visibility"] is not None]
            # brouillard : code temps 45/48 (brouillard, brouillard givrant) ou visibilité < 1 km
            fog = {k: ((p["weather_code"] or 0) in (45, 48)) or (p["visibility"] is not None and p["visibility"] < VISI_BROUILLARD)
                   for k, p in per.items()}
            fg = sum(fog.values()) / n
            rf = sum(x >= PLUIE_MM for x in pr) / n
            dt = datetime.strptime(t, "%Y-%m-%dT%H:%M").replace(tzinfo=TZ) + timedelta(minutes=30)
            el = sun_elev(dt)
            c_med, g_med = med(cl), med(gu)
            # confiance
            if n < 3 or di >= 7:
                conf = "faible"
            elif di >= 4 or (0.25 <= rf <= 0.75 and n >= 3) or (not ENS and max(cl) - min(cl) > 60) or (
                    (max(gu) - min(gu) if not ENS or len(gu) < 10 else statistics.quantiles(gu, n=10)[8] - statistics.quantiles(gu, n=10)[0]) > 20):
                conf = "moyenne"
            else:
                conf = "bonne"
            h = {
                "h": hh, "n": n, "rf": round(rf, 2), "pr": round(med(pr), 1),
                "fg": round(fg, 2), "nfg": sum(fog.values()),
                "vi": round(min(vi) / 1000, 1) if vi else None,   # km, modèle le plus pessimiste
                "cl": round(c_med), "cmin": round(min(cl)), "cmax": round(max(cl)),
                "gu": round(g_med), "ws": round(med(ws)) if ws else None,
                "t": round(med(te), 1) if te else None, "el": round(el, 1),
                "ci": ciel(el, c_med, fg),
                "st": statut(rf, round(g_med), fg, c_med, max(cl) if not ENS else statistics.quantiles(cl, n=10)[7]), "conf": conf,
            }
            h["po"] = portrait(h)
            h["why"] = causes(h)
            if di < 3 and not ENS:
                h["m"] = {k: [round(p["cloud_cover"]), round(p["precipitation"], 1),
                              round(p["wind_gusts_10m"]) if p["wind_gusts_10m"] is not None else None,
                              round(p["temperature_2m"], 1) if p["temperature_2m"] is not None else None,
                              round(p["visibility"] / 1000, 1) if p["visibility"] is not None else None,
                              1 if fog[k] else 0]
                          for k, p in per.items()}
            hours.append(h)
        valid = [h for h in hours if h["st"] != "na"]
        day = {"d": ds, "sr": sr[11:16], "ss": ss[11:16], "hours": hours if di < 3 else [],
               "day": agrege(valid)}
        if 3 <= di < 7:
            day["am"] = agrege([h for h in valid if h["h"] < 13], "toute la matinée")
            day["pm"] = agrege([h for h in valid if h["h"] >= 13], "tout l'après-midi")
        days.append(day)
        # conserve les heures (sans détail par modèle) pour les meilleurs créneaux J1-7
        day["_h"] = valid
    # meilleurs créneaux sur 7 jours : plages de beau temps (parfait ou bon) d'au moins 2 h
    best = []
    for di, day in enumerate(days[:7]):
        run = []
        for h in day["_h"] + [{"st": "fin", "h": 99}]:
            if h["st"] in BEAU and (not run or h["h"] == run[-1]["h"] + 1):
                run.append(h)
                continue
            if len(run) >= 2:
                npf = sum(x["st"] == "parfait" for x in run)
                best.append({"d": day["d"], "a": run[0]["h"], "b": run[-1]["h"] + 1,
                             "st": "parfait" if npf >= len(run) / 2 else "vert",
                             "np": npf, "n": len(run),
                             "doree": any(x["ci"] == "doree" for x in run),
                             "po": any(x["po"] for x in run),
                             "cl": round(sum(x["cl"] for x in run) / len(run)),
                             "conf": min((x["conf"] for x in run), key=["faible", "moyenne", "bonne"].index)})
            run = [h] if h["st"] in BEAU else []
    for day in days:
        day.pop("_h", None)
    data = {
        "maj": datetime.now(TZ).strftime("%Y-%m-%dT%H:%M"), "lieu": NOM,
        "modeles": [{"k": k, "nom": n, "info": i} for k, n, i in sources], "mode": "ensemble" if ENS else "modeles",
        "seuils": {"pluie_mm": PLUIE_MM, "rafale_o": RAFALE_ORANGE, "rafale_r": RAFALE_ROUGE,
                   "pluie_o": PLUIE_ORANGE, "pluie_r": PLUIE_ROUGE, "couvert": COUVERT,
                   "parfait_cl": PARFAIT_CL, "parfait_clmax": PARFAIT_CLMAX, "parfait_g": PARFAIT_RAFALE,
                   "visi_km": VISI_BROUILLARD / 1000},
        "jours": days, "best": best,
    }
    tpl = globals().get("TEMPLATE") or open("template.html", encoding="utf-8").read()
    html = tpl.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    open(out, "w", encoding="utf-8").write(html)
    print("OK", out, len(html), "octets,", len(best), "créneaux")


TEMPLATE = r'''<title>Météo shooting Lille</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root{
  --ground:#F2F4F3;--surface:#FFFFFF;--ink:#17211E;--muted:#5B6964;--line:#DCE2DF;
  --gold:#C98A1E;--gold-bg:#F7E9CC;--good:#2E8B57;--good-bg:#DDF0E4;--warn:#C9701A;--warn-bg:#FBE6D2;
  --bad:#C4413A;--bad-bg:#F8DCDA;--na-bg:#E9EDEB;--sel:#17211E;--top:#1E66C8;--top-bg:#D8E6FA;
  --f-disp:"Bricolage Grotesque",ui-sans-serif,system-ui,sans-serif;
  --f-body:"IBM Plex Sans",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
  --f-mono:"IBM Plex Mono",ui-monospace,SFMono-Regular,Menlo,monospace;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;
  --ground:#0E1412;--surface:#17201D;--ink:#E4ECE8;--muted:#93A39D;--line:#2A3531;
  --gold:#E2A640;--gold-bg:#3A2E17;--good:#4FB67C;--good-bg:#173226;--warn:#E8963F;--warn-bg:#3A2716;
  --bad:#E0625A;--bad-bg:#3B1C1A;--na-bg:#1E2825;--sel:#E4ECE8;--top:#6FAAF5;--top-bg:#152C4A;}}
:root[data-theme="dark"]{color-scheme:dark;
  --ground:#0E1412;--surface:#17201D;--ink:#E4ECE8;--muted:#93A39D;--line:#2A3531;
  --gold:#E2A640;--gold-bg:#3A2E17;--good:#4FB67C;--good-bg:#173226;--warn:#E8963F;--warn-bg:#3A2716;
  --bad:#E0625A;--bad-bg:#3B1C1A;--na-bg:#1E2825;--sel:#E4ECE8;--top:#6FAAF5;--top-bg:#152C4A;}
body{background:var(--ground);color:var(--ink);font:15px/1.5 var(--f-body)}
.wrap{max-width:980px;margin:0 auto;padding-inline:16px;padding-block:20px 48px;display:flex;flex-direction:column;gap:28px}
h1,h2,h3{font-family:var(--f-disp);margin:0;text-wrap:balance;letter-spacing:-.01em}
h1{font-size:30px;line-height:1.1}
h2{font-size:20px}
h3{font-size:16px}
.muted{color:var(--muted)}
.mono{font-family:var(--f-mono);font-variant-numeric:tabular-nums}
header{display:flex;flex-direction:column;gap:6px}
.eyebrow{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.stale{background:var(--warn-bg);color:var(--ink);border-radius:8px;padding:8px 12px;font-size:14px}
section{display:flex;flex-direction:column;gap:12px}
.sec-head{display:flex;flex-direction:column;gap:2px}
.pill{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:2px 10px;font-size:13px;font-weight:600;white-space:nowrap}
.pill::before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.parfait{background:var(--top-bg);color:var(--top)}
.vert{background:var(--good-bg);color:var(--good)}
.orange{background:var(--warn-bg);color:var(--warn)}
.rouge{background:var(--bad-bg);color:var(--bad)}
.na{background:var(--na-bg);color:var(--muted)}
/* meilleurs créneaux */
.best{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}
.slot{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:4px}
.slot .when{font-family:var(--f-disp);font-weight:700;font-size:17px}
.slot .tags{display:flex;flex-wrap:wrap;gap:6px;font-size:13px}
.tag{border-radius:6px;padding:1px 8px;background:var(--na-bg);color:var(--ink)}
.tag.gold{background:var(--gold-bg);color:var(--gold);font-weight:600}
.empty{background:var(--surface);border:1px dashed var(--line);border-radius:10px;padding:14px}
/* tableau horaire */
.day{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 0 12px;display:flex;flex-direction:column;gap:10px}
.day-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:4px 12px;padding-inline:14px}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
table.hr{border-collapse:separate;border-spacing:0;font-size:13px}
table.hr th,table.hr td{padding:5px 0;text-align:center;min-width:48px;border-bottom:1px solid var(--line)}
table.hr tr:last-child td{border-bottom:0}
table.hr th.lab{position:sticky;left:0;z-index:1;background:var(--surface);text-align:left;font-weight:500;color:var(--muted);min-width:78px;padding-inline:14px 8px;font-size:12px}
table.hr thead td{font-family:var(--f-mono);font-weight:500}
table.hr td.col{cursor:pointer}
table.hr td.past{opacity:.38}
table.hr td.sel{box-shadow:inset 1px 0 0 var(--sel),inset -1px 0 0 var(--sel)}
.cell{display:block;height:22px;margin:0 3px;border-radius:5px}
.cell.parfait{background:var(--top)}.cell.vert{background:var(--good)}.cell.orange{background:var(--warn)}.cell.rouge{background:var(--bad)}.cell.na{background:var(--na-bg)}
.cell::before{display:none}
.li{font-size:11px;font-weight:600}
.li.doree{color:var(--gold)}.li.soleil{color:var(--top)}.li.nuageux{color:var(--muted)}.li.voile{color:var(--muted)}.li.couvert{color:var(--warn)}.li.brouillard{color:var(--bad)}
.tag.po{background:var(--good-bg);color:var(--good)}
.conf-b{color:var(--good)}.conf-m{color:var(--warn)}.conf-f{color:var(--bad)}
.detail{padding-inline:14px;font-size:13px}
.detail table{border-collapse:collapse;width:100%;max-width:560px}
.detail th,.detail td{text-align:right;padding:4px 8px;border-bottom:1px solid var(--line)}
.detail th:first-child,.detail td:first-child{text-align:left}
.detail th{font-weight:500;color:var(--muted)}
.hint{padding-inline:14px;font-size:12.5px}
/* demi-journées */
.halves{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:10px}
.hcard{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px}
.half{display:grid;grid-template-columns:92px 1fr;gap:8px;align-items:start;font-size:13.5px}
.half .nm{font-weight:600}
/* tendance */
.trend{background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.trow{display:grid;grid-template-columns:118px 110px 1fr;gap:10px;align-items:center;padding:9px 14px;border-bottom:1px solid var(--line);font-size:13.5px}
.trow:last-child{border-bottom:0}
@media (max-width:520px){.trow{grid-template-columns:1fr auto}.trow .txt{grid-column:1/-1}}
/* légende */
.why{font-size:13px;line-height:1.45;color:var(--ink)}
.why b{font-weight:600}
.day > .why{padding-inline:14px}
.cause{font-size:11px;font-weight:600;font-family:var(--f-body)}
.cause.g2{color:var(--bad)}.cause.g1{color:var(--warn)}.cause.g0{color:var(--muted)}
.legend{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;font-size:13.5px}
.legend div{display:flex;flex-direction:column;gap:4px}
.legend ul{margin:0;padding-left:18px}
footer{font-size:12.5px}
button.lnk{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer}
:focus-visible{outline:2px solid var(--gold);outline-offset:2px}
</style>

<div class="wrap">
  <header>
    <span class="eyebrow">Planning photo extérieur</span>
    <h1>Météo shooting · <span id="lieu">Lille</span></h1>
    <span class="muted" id="maj"></span>
    <div class="stale" id="stale" hidden></div>
  </header>

  <section>
    <div class="sec-head">
      <h2>Meilleurs créneaux des 7 prochains jours</h2>
      <span class="muted">Au moins 2 heures de suite de beau temps (Parfait ou Bon), de jour. Les créneaux « Portraits possibles » ont un ciel voilé ou un soleil bas : lumière moins dure.</span>
    </div>
    <div class="best" id="best"></div>
  </section>

  <section>
    <div class="sec-head">
      <h2>3 prochains jours, heure par heure</h2>
      <span class="muted">Du lever au coucher du soleil. Le verdict de chaque jour est expliqué juste sous son titre. Touchez une heure pour le détail.</span>
    </div>
    <div id="hourly" style="display:flex;flex-direction:column;gap:12px"></div>
  </section>

  <section>
    <div class="sec-head">
      <h2>Jours 4 à 7, matin et après-midi</h2>
      <span class="muted">Matin : du lever à 13 h. Après-midi : de 13 h au coucher.</span>
    </div>
    <div class="halves" id="halves"></div>
  </section>

  <section>
    <div class="sec-head">
      <h2>Jours 8 à 16, tendance</h2>
      <span class="muted">Indicatif seulement : à cette distance, les modèles se trompent souvent.</span>
    </div>
    <div class="trend" id="trend"></div>
  </section>

  <section>
    <h2>Comment lire la page</h2>
    <div class="legend">
      <div><h3>Verdict</h3>
        <span><span class="pill parfait">Parfait</span> grand soleil : <span id="s-pc"></span> % de nuages au plus (médiane), aucun modèle au-dessus de <span id="s-pcm"></span> %, pas de pluie, rafales ≤ <span id="s-pg"></span> km/h</span>
        <span><span class="pill vert">Bon</span> beau temps : pas de pluie, pas de brouillard, ciel non couvert, rafales ≤ <span id="s-ro"></span> km/h</span>
        <span><span class="pill orange">Moyen</span> pluie possible, rafales &gt; <span id="s-ro2"></span> km/h, ciel couvert (≥ <span id="s-cv"></span> % de nuages) ou brouillard prévu par un tiers des modèles</span>
        <span><span class="pill rouge">Mauvais</span> pluie probable ou rafales &gt; <span id="s-rr"></span> km/h</span>
        <span>Chaque heure est classée par ces règles ; la ligne « Cause » du tableau dit laquelle a joué. Une journée ou une demi-journée prend le verdict de la majorité de ses heures : 5 h mauvaises et 6 h moyennes donnent une journée « Moyen ». La phrase « Pourquoi » sous chaque jour détaille les heures concernées.</span>
      </div>
      <div><h3>Ciel</h3>
        <span><span class="li doree">Dorée</span> soleil à moins de 7° au-dessus de l'horizon, ciel non couvert</span>
        <span><span class="li soleil">Soleil</span> moins de 40 % de nuages</span>
        <span><span class="li nuageux">Nuageux</span> 40 à 69 % · <span class="li voile">Voilé</span> 70 à 89 % : trouées, lumière changeante, portraits jouables</span>
        <span><span class="li couvert">Couvert</span> 90 % ou plus : ciel gris, pas de relief</span>
        <span><span class="li brouillard">Brouillard</span> code temps « brouillard » ou visibilité sous <span id="s-vk"></span> km chez au moins un tiers des modèles</span>
        <span><b>Visibilité</b> : valeur la plus basse parmi les modèles qui la fournissent (Météo-France et ECMWF ne la donnent pas via Open-Meteo).</span>
      </div>
      <div><h3>Croisement des modèles</h3>
        <span>Chaque heure compare jusqu'à <span id="nbmod"></span> modèles météo. La couverture nuageuse, les rafales et la température affichées sont la valeur médiane. « Pluie 2/5 » veut dire que 2 modèles sur 5 prévoient au moins <span id="s-mm"></span> mm dans l'heure ; « Brouillard 2/6 » suit la même logique.</span>
        <span><b>Confiance</b> : <span class="conf-b">bonne</span> si les modèles sont d'accord, <span class="conf-m">moyenne</span> s'ils divergent ou au-delà de 3 jours, <span class="conf-f">faible</span> au-delà de 7 jours ou avec moins de 3 modèles.</span>
      </div>
    </div>
  </section>

  <footer class="muted" id="foot"></footer>
</div>

<script>
const DATA = /*__DATA__*/null;
(function(){
  if(!DATA){document.getElementById('maj').textContent='Données absentes.';return;}
  const $=id=>document.getElementById(id);
  const fmtDay=new Intl.DateTimeFormat('fr-FR',{weekday:'long',day:'numeric',month:'long'});
  const fmtShort=new Intl.DateTimeFormat('fr-FR',{weekday:'short',day:'numeric',month:'short'});
  const d=s=>{const [y,m,dd]=s.split('-').map(Number);return new Date(y,m-1,dd,12)};
  const cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
  const ST={parfait:'Parfait',vert:'Bon',orange:'Moyen',rouge:'Mauvais',na:'—'};
  const LI={doree:'Dorée',soleil:'Soleil',nuageux:'Nuageux',voile:'Voilé',couvert:'Couvert',brouillard:'Brouill.','':''};
  const CF={bonne:['conf-b','Bonne'],moyenne:['conf-m','Moyenne'],faible:['conf-f','Faible']};
  const el=(t,c,h)=>{const e=document.createElement(t);if(c)e.className=c;if(h!=null)e.innerHTML=h;return e};
  const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
  const CA={pluie:'Pluie',vent:'Vent',brouillard:'Brouill.',couvert:'Couvert',nuages:'Nuages',incertain:'Incert.'};
  const why=h=>(h&&h.why)||[];
  const worst=h=>why(h).slice().sort((a,b)=>b[1]-a[1])[0];
  const whyTxt=h=>{const w=why(h);if(!h||h.st==='na')return '';if(!w.length)return h.st==='parfait'?'Ciel dégagé, vent faible, aucun modèle ne prévoit de pluie.':'';
    const t=w.map(x=>x[2]).join(' ; ');return cap(t)+'.';};
  const nbMod=DATA.modeles.length;
  const S=DATA.seuils;
  $('s-ro').textContent=S.rafale_o;$('s-ro2').textContent=S.rafale_o;$('s-rr').textContent=S.rafale_r;$('s-pc').textContent=S.parfait_cl;$('s-pcm').textContent=S.parfait_clmax;$('s-pg').textContent=S.parfait_g;$('s-cv').textContent=S.couvert;$('s-vk').textContent=String(S.visi_km).replace('.',',');$('s-mm').textContent=String(S.pluie_mm).replace('.',',');$('nbmod').textContent=nbMod;
  $('lieu').textContent=DATA.lieu;

  const maj=new Date(DATA.maj);
  $('maj').textContent='Mise à jour le '+cap(fmtDay.format(maj))+' à '+DATA.maj.slice(11,16).replace(':','h')+' · actualisée automatiquement 2 fois par jour';
  const now=new Date();
  const ageH=(now-maj)/36e5;
  if(ageH>18){$('stale').hidden=false;$('stale').textContent='Attention : ces prévisions datent de plus de '+Math.floor(ageH)+' heures. La mise à jour automatique n\'a peut-être pas tourné.';}
  const todayStr=now.getFullYear()+'-'+String(now.getMonth()+1).padStart(2,'0')+'-'+String(now.getDate()).padStart(2,'0');
  const J=DATA.jours.filter(j=>j.d>=todayStr);
  const offset=DATA.jours.length-J.length; // jours déjà passés si la page n'a pas été actualisée

  // Meilleurs créneaux
  const best=DATA.best.filter(b=>b.d>todayStr||(b.d===todayStr&&b.b>now.getHours()));
  const bw=$('best');
  if(!best.length){bw.append(el('div','empty','Aucun créneau de 2 heures de beau temps dans les 7 jours. Regardez les heures orange du tableau : c\'est souvent un ciel couvert, du brouillard, un vent un peu fort ou une petite pluie possible.'));}
  best.forEach(b=>{
    const c=el('div','slot');
    c.append(el('span','muted',cap(fmtDay.format(d(b.d)))));
    c.append(el('span','when',b.a+' h – '+b.b+' h'));
    const t=el('div','tags');
    t.append(el('span','pill '+b.st,ST[b.st]+(b.st==='parfait'?'':b.np?' · '+b.np+' h parfaites':'')));
    if(b.doree)t.append(el('span','tag gold','Heure dorée incluse'));
    if(b.po)t.append(el('span','tag po','Portraits possibles'));
    t.append(el('span','tag','Nuages '+b.cl+' %'));
    t.append(el('span','tag '+CF[b.conf][0],'Confiance '+CF[b.conf][1].toLowerCase()));
    c.append(t);bw.append(c);
  });

  // Heure par heure
  const hw=$('hourly');
  J.slice(0,Math.max(0,3-offset)).forEach(j=>{
    const box=el('div','day');
    const hd=el('div','day-head');
    hd.append(el('h3','',cap(fmtDay.format(d(j.d)))));
    const sum=j.day?`<span class="pill ${j.day.st}">${ST[j.day.st]}</span> `:'';
    hd.append(el('span','muted',sum+'Lever '+j.sr.replace(':','h')+' · coucher '+j.ss.replace(':','h')));
    box.append(hd);
    if(j.day&&j.day.why)box.append(el('div','why','<b>Pourquoi '+ST[j.day.st].toLowerCase()+' :</b> '+esc(j.day.why)));
    const sc=el('div','scroll');const tb=el('table','hr');
    const rows=[['Heure',h=>h.h+'h',true],['Verdict',h=>`<span class="cell ${h.st}" title="${ST[h.st]}. ${esc(whyTxt(h))}"></span>`],['Cause',h=>{const w=worst(h);return w?`<span class="cause g${w[1]}">${CA[w[0]]}</span>`:(h.st==='parfait'?'<span class="cause g0">—</span>':'')}],['Ciel',h=>`<span class="li ${h.ci||''}">${LI[h.ci||'']}</span>`],['Nuages',h=>h.cl!=null?h.cl+'%':'—'],['Brouillard',h=>h.n?(h.nfg||0)+'/'+h.n:'—'],['Visibilité',h=>h.vi!=null?(h.vi<0.1?'&lt;0,1':String(h.vi).replace('.',',')):'—'],['Pluie',h=>h.n?Math.round(h.rf*h.n)+'/'+h.n:'—'],['Rafales',h=>h.gu!=null?h.gu:'—'],['Temp.',h=>h.t!=null?Math.round(h.t)+'°':'—'],['Confiance',h=>h.conf?`<span class="${CF[h.conf][0]}">${CF[h.conf][1].slice(0,3)}.</span>`:'—']];
    const thead=el('thead'),tbody=el('tbody');
    rows.forEach((r,ri)=>{
      const tr=el('tr');tr.append(el('th','lab',r[0]+(r[0]==='Rafales'?' <span class="mono">km/h</span>':r[0]==='Visibilité'?' <span class="mono">km</span>':'')));
      j.hours.forEach((h,hi)=>{
        const past=j.d===todayStr&&h.h<now.getHours();
        const td=el('td','col mono'+(past?' past':''),r[1](h));td.dataset.i=hi;
        tr.append(td);
      });
      (ri===0?thead:tbody).append(tr);
    });
    tb.append(thead,tbody);sc.append(tb);box.append(sc);
    const det=el('div','detail');det.hidden=true;
    const hint=el('div','hint muted','Touchez une heure pour voir pourquoi elle est classée ainsi et ce que prévoit chaque modèle.');
    box.append(hint,det);
    tb.addEventListener('click',e=>{
      const td=e.target.closest('td.col');if(!td)return;
      const i=+td.dataset.i;const h=j.hours[i];
      tb.querySelectorAll('td.sel').forEach(x=>x.classList.remove('sel'));
      tb.querySelectorAll(`td[data-i="${i}"]`).forEach(x=>x.classList.add('sel'));
      if(!h||!h.m){det.hidden=false;det.innerHTML='<span class="muted">Pas de détail pour cette heure.</span>';return;}
      let html=`<p class="why" style="margin:4px 0 6px"><b>${h.h} h – ${h.h+1} h : ${ST[h.st]}.</b> ${esc(whyTxt(h))}</p><p style="margin:0 0 8px" class="muted">Soleil à ${String(h.el).replace('.',',')}° · vent moyen ${h.ws??'—'} km/h · nuages de ${h.cmin} à ${h.cmax} % selon les modèles</p><div class="scroll"><table><thead><tr><th>Modèle</th><th>Nuages</th><th>Pluie mm</th><th>Rafales</th><th>Temp.</th><th>Visib. km</th><th>Brouillard</th></tr></thead><tbody>`;
      DATA.modeles.forEach(m=>{const v=h.m[m.k];if(!v)return;html+=`<tr><td>${esc(m.nom)} <span class="muted">${esc(m.info)}</span></td><td class="mono">${v[0]} %</td><td class="mono">${String(v[1]).replace('.',',')}</td><td class="mono">${v[2]??'—'}</td><td class="mono">${v[3]!=null?Math.round(v[3])+'°':'—'}</td><td class="mono">${v[4]!=null?(v[4]<0.1?'&lt;0,1':String(v[4]).replace('.',',')):'—'}</td><td>${v[5]?'<span class="li brouillard">oui</span>':'non'}</td></tr>`;});
      const absents=DATA.modeles.filter(m=>!h.m[m.k]).map(m=>m.nom);
      html+='</tbody></table></div>'+(absents.length?`<p class="muted" style="margin:6px 0 0">Ne prévoient pas si loin : ${absents.map(esc).join(', ')}.</p>`:'');
      det.innerHTML=html;det.hidden=false;hint.hidden=true;
    });
    hw.append(box);
  });
  if(!hw.children.length)hw.append(el('div','empty','Prévisions horaires indisponibles : la page n\'a pas été actualisée récemment.'));

  // Demi-journées
  const halfTxt=a=>{
    if(!a)return '<span class="muted">Pas de données</span>';
    const parts=[`<span class="pill ${a.st}">${ST[a.st]}</span>`];
    const bits=[];
    if(a.best)bits.push('Meilleur : '+a.best[0]+' h – '+a.best[1]+' h');
    if(a.np)bits.push(a.np+' h parfaites');
    if(a.fg>=0.34)bits.push('Brouillard possible');
    if(a.po)bits.push('Portraits possibles');
    bits.push('Nuages '+a.cl+' %');
    bits.push('Rafales max '+a.gu+' km/h');
    bits.push(a.tmin+'° à '+a.tmax+'°');
    return parts.join('')+(a.why?`<div class="why">${esc(a.why)}</div>`:'')+`<div class="muted">${bits.join(' · ')}</div>`;
  };
  const hv=$('halves');
  J.slice(Math.max(0,3-offset),Math.max(0,7-offset)).forEach(j=>{
    const c=el('div','hcard');
    const hd=el('div','day-head');hd.style.paddingInline='0';
    hd.append(el('h3','',cap(fmtDay.format(d(j.d)))));
    const cf=j.day?CF[j.day.conf]:null;
    if(cf)hd.append(el('span',cf[0],'Confiance '+cf[1].toLowerCase()));
    c.append(hd);
    [['Matin',j.am],['Après-midi',j.pm]].forEach(([n,a])=>{
      const r=el('div','half');r.append(el('span','nm',n));r.append(el('div','',halfTxt(a)));c.append(r);
    });
    c.append(el('span','muted',`<span style="font-size:12.5px">Lever ${j.sr.replace(':','h')} · coucher ${j.ss.replace(':','h')}</span>`));
    hv.append(c);
  });

  // Tendance
  const tw=$('trend');
  J.slice(Math.max(0,7-offset)).forEach(j=>{
    const r=el('div','trow');
    r.append(el('span','',cap(fmtShort.format(d(j.d)))));
    const a=j.day;
    r.append(el('span','',a?`<span class="pill ${a.st}">${ST[a.st]}</span>`:'—'));
    r.append(el('span','txt muted',a?`${a.nv} h de beau temps sur ${a.n}${a.np?' dont '+a.np+' parfaites':''} · nuages ${a.cl} %${a.fg>=0.34?' · brouillard possible':''} · rafales max ${a.gu} km/h · ${a.tmin}° à ${a.tmax}°`+(a.why?'<br><span class="why">'+esc(a.why)+'</span>':''):'Pas de données'));
    tw.append(r);
  });

  $('foot').innerHTML='Données : <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a>, modèles '+DATA.modeles.map(m=>esc(m.nom)+' ('+esc(m.info)+')').join(', ')+'. Certains modèles ne prévoient que 2 à 7 jours : au-delà, le croisement repose sur moins de modèles. Point de calcul : centre de Lille.'+(DATA.mode==='ensemble'?' Mode secours : Open-Meteo a refusé la requête habituelle, cette mise à jour utilise les prévisions d\'ensemble (une centaine de scénarios) plus Yr et le DWD.':'');
})();
</script>
'''


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "meteo.html")
