"""Acht header-afbeeldingen voor Nuvio: jouw ontwerp blijft staan, de miniaturen komen van TMDB."""
import csv, gzip, io, os, random, re, math, datetime as dt, requests
from zoneinfo import ZoneInfo
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops, ImageOps

PROFILES = (1, 2)
TOP_RATING, TOP_VOTES = 8.4, 200_000
NEW_DAYS = 92
ASIAN = {"ja", "ko", "zh", "cn", "th", "hi", "ta", "te", "ml", "kn", "bn", "id", "vi", "tl", "ms", "ur", "pa", "mr"}
ASIA = {"JP", "KR", "CN", "HK", "TW", "TH", "IN", "ID", "VN", "PH", "MY", "PK", "BD"}
NOW = dt.datetime.now(ZoneInfo("Europe/Amsterdam"))
TODAY = NOW.date()
_S = NOW - dt.timedelta(hours=3, minutes=30)
# nieuw bij elke run, ook handmatig: GitHub nummert elke run door
SLOT = int(os.environ.get("GITHUB_RUN_NUMBER") or _S.date().toordinal() * 3 + _S.hour // 8)
CACHE = {}

# ---------------------------------------------------------------- TMDB
def get(path, **p):
    key = (path, tuple(sorted(p.items())))
    if key not in CACHE:
        r = requests.get("https://api.themoviedb.org/3" + path,
                         params={"api_key": os.environ["TMDB_API_KEY"], **p}, timeout=60)
        r.raise_for_status()
        CACHE[key] = r.json()
    return CACHE[key]

def listing(path, kind=None, pages=1, **p):
    out = []
    for page in range(1, pages + 1):
        data = get(path, page=page, **p)
        out += [(kind or x.get("media_type"), x) for x in data.get("results", [])]
        if page >= data.get("total_pages", 1):
            break
    return [i for i in out if i[0] in ("movie", "tv")]

def ok(x, anim=False):
    genres = set(x.get("genre_ids") or [g["id"] for g in x.get("genres", [])])
    if x.get("original_language") in ASIAN or set(x.get("origin_country") or []) & ASIA:
        return False
    if not anim and 16 in genres:
        return False
    return not genres & {10763, 10764, 10767}          # nieuws, reality, talkshows

def picture(path, size="w780"):
    r = requests.get(f"https://image.tmdb.org/t/p/{size}{path}", timeout=60)
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content))

def best(images):
    images = [i for i in images if not i["file_path"].endswith(".svg")]
    return max(images, key=lambda i: (i.get("vote_average", 0), i.get("vote_count", 0)), default=None)

def assets(kind, ident, logo):
    """Poster zonder tekst (anders een beeld zonder tekst) en eventueel het titellogo."""
    d = get(f"/{kind}/{ident}/images", include_image_language="en,null")
    clean = [i for i in d.get("posters", []) if i.get("iso_639_1") is None]
    clean = best(clean) or best([i for i in d.get("backdrops", []) if i.get("iso_639_1") is None])
    mark = best([i for i in d.get("logos", []) if i.get("iso_639_1") == "en"]) if logo else None
    if not clean or (logo and not mark):
        return None
    art = picture(clean["file_path"]).convert("RGB")
    return art, picture(mark["file_path"], "w500").convert("RGBA") if mark else None

def choose(items, count, name, logo=False, anim=False, pool=3, blocked=()):
    """Kies uit de bovenste titels; volgorde wisselt per run, nooit dubbel."""
    items = [i for i in dict(((k, x["id"]), (k, x)) for k, x in items).values()
             if ok(i[1], anim) and (i[0], i[1]["id"]) not in blocked]
    top = items[:count * pool]
    random.Random(f"{name}-{SLOT}").shuffle(top)
    chosen = []
    for kind, x in top + items[count * pool:]:
        try:
            a = assets(kind, x["id"], logo)
        except requests.RequestException:
            a = None
        if a:
            chosen.append({"kind": kind, "id": x["id"], "title": x.get("title") or x.get("name"),
                           "art": a[0], "logo": a[1], **{k: x[k] for k in ("score",) if k in x}})
        if len(chosen) == count:
            break
    if len(chosen) < count:
        raise RuntimeError(f"te weinig titels ({len(chosen)} van {count})")
    return chosen

def alternate(a, b):
    out = []
    for i in range(max(len(a), len(b))):
        out += a[i:i + 1] + b[i:i + 1]
    return out

# ---------------------------------------------------------------- tekenen
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"

def font(size, weight):
    path = "/tmp/Montserrat.ttf"
    if not os.path.exists(path):
        r = requests.get(FONT_URL, timeout=60)
        r.raise_for_status()
        open(path, "wb").write(r.content)
    f = ImageFont.truetype(path, size)
    f.set_variation_by_name(weight)
    return f

def card(t, style, size):
    """Eén platte miniatuur; style: None, 'logo' of 'score'."""
    w, h = size
    im = ImageOps.fit(t["art"], size, Image.LANCZOS, centering=(0.5, 0.2))
    if style is None:
        return im
    g = Image.new("L", (1, h))
    g.putdata([int(245 * min(1, max(0, (y / h - 0.52) / 0.3))) for y in range(h)])
    im.paste((8, 7, 6), (0, 0), g.resize(size))
    d = ImageDraw.Draw(im)
    if style == "logo":
        mark = t["logo"].crop(t["logo"].getbbox())
        mark = ImageOps.contain(mark, (int(w * 0.84), int(h * 0.15)), Image.LANCZOS)
        a = np.array(mark).astype(float)
        seen = a[..., 3] > 128
        if seen.any() and a[..., :3][seen].mean() < 70:     # donker logo: wit maken
            a[..., :3] = 255
            mark = Image.fromarray(a.astype(np.uint8), "RGBA")
        im.paste(mark, ((w - mark.width) // 2, int(h * 0.86) - mark.height // 2), mark)
        return im
    orange, cx, cy = (226, 154, 96), w * 0.125, h * 0.775
    pts = [(cx + (22 if i % 2 == 0 else 9) * math.sin(i * math.pi / 5),
            cy - (22 if i % 2 == 0 else 9) * math.cos(i * math.pi / 5)) for i in range(10)]
    d.polygon(pts, fill=orange)
    d.text((w * 0.21, cy), t["score"], font=font(int(w * 0.19), "SemiBold"), fill=orange, anchor="lm")
    for px in range(int(w * 0.105), 14, -2):
        f, lines = font(px, "Medium"), [""]
        for word in t["title"].upper().split():
            s = (lines[-1] + " " + word).strip()
            if f.getlength(s) > w * 0.88 and lines[-1]:
                lines.append(word)
            else:
                lines[-1] = s
        if len(lines) <= 2 and max(map(f.getlength, lines)) <= w * 0.88:
            break
    for i, line in enumerate(lines[:2]):
        d.text((w * 0.067, h * 0.855 + i * px * 1.2), line, font=f, fill=(240, 236, 230), anchor="ls")
    return im

def coeffs(dst, src):
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        B += [u, v]
    return np.linalg.solve(np.array(A, float), np.array(B, float))

def place(img, quad, flat, reflect, keep):
    cx, cy = sum(p[0] for p in quad) / 4, sum(p[1] for p in quad) / 4
    inner = [(x + (3 if x < cx else -3), y + (3 if y < cy else -3)) for x, y in quad]
    cw, ch = flat.size
    c = coeffs(inner, [(0, 0), (cw, 0), (cw, ch), (0, ch)])
    warp = flat.transform(img.size, Image.PERSPECTIVE, c, Image.BICUBIC)
    if keep:                                    # onderkant met dienstlogo van het origineel houden
        flat_mask = Image.new("L", flat.size, 0)
        ImageDraw.Draw(flat_mask).rectangle([0, 0, cw, int(ch * keep)], fill=255)
        mask = flat_mask.transform(img.size, Image.PERSPECTIVE, c, Image.BILINEAR)
    else:
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).polygon(inner, fill=255)
    out = Image.composite(warp, img, mask.filter(ImageFilter.GaussianBlur(1.2)))
    if reflect:                                 # spiegeling opnieuw opbouwen
        W, H = out.size
        (blx, bly), (brx, bry) = inner[3], inner[2]
        length = int((bry - inner[1][1]) * 0.4)
        a = np.array(out).astype(float)
        s = a.copy()
        for x in range(int(max(0, blx + 2)), int(min(W - 1, brx - 2)) + 1):
            edge = int(bly + (bry - bly) * (x - blx) / max(1, brx - blx)) + 5
            n = min(length, H - edge)
            if n <= 0:
                continue
            d = np.arange(n)
            fade = np.clip(1 - d / length, 0, 1)[:, None]
            a[edge:edge + n, x] = a[edge:edge + n, x] * 0.08 + s[np.clip(edge - 10 - d, 0, H - 1), x] * 0.22 * fade
        out = Image.fromarray(a.clip(0, 255).astype(np.uint8))
    return out

def quads(text):
    return [[tuple(map(int, p.split(","))) for p in c.split()] for c in text.split(";")]

# per ontwerp: bestand, hoekpunten van de kaarten (in pixels van het origineel)
LAYOUT = {
 "top-rated": ("tpl-top-rated.jpg", quads("489,279 597,258 597,572 489,562;607,254 729,235 729,585 607,573;742,232 874,208 874,601 742,586;887,201 1033,175 1033,621 887,603;1043,171 1218,134 1219,649 1043,627")),
 "new-releases": ("tpl-new-releases.jpg", quads("526,268 627,244 629,564 526,556;635,240 741,219 741,575 635,565;750,216 853,192 853,582 750,575;863,188 971,168 971,591 863,583;985,166 1121,138 1122,602 985,592;1133,136 1250,112 1250,610 1133,603")),
 "trending": ("tpl-trending.jpg", quads("534,122 695,146 695,632 534,634;714,149 854,169 854,612 714,622;868,171 983,185 983,607 868,611;994,189 1096,203 1096,601 994,605;1105,206 1211,219 1211,588 1105,594")),
 "popular": ("tpl-popular.jpg", quads("478,275 603,257 603,570 478,563;617,251 741,231 741,579 617,572;757,225 902,206 902,588 757,581;917,195 1064,169 1064,597 917,589;1081,163 1218,136 1219,609 1081,602")),
 "top10": ("tpl-top10.png", quads("551,286 720,265 718,753 548,742;732,262 895,243 895,767 730,754;909,240 1088,220 1086,783 908,768;1101,217 1282,197 1281,800 1100,784;1296,194 1502,168 1502,821 1295,802")),
 "public-lists": ("tpl-public-lists.png", quads("750,147 915,115 868,375 701,374;929,130 1079,105 1035,326 882,333;1109,63 1259,37 1199,316 1049,314;1265,91 1421,69 1364,331 1212,323;1422,136 1629,110 1583,331 1377,339;731,385 832,377 807,564 701,563;846,350 982,341 956,558 814,553;992,340 1111,329 1083,563 963,559;1127,333 1265,335 1219,565 1085,564;1279,351 1457,356 1411,591 1229,577;1476,352 1647,358 1606,576 1431,567;640,564 770,573 725,748 598,732;786,560 912,571 863,765 738,750;924,565 1057,576 1007,784 875,767;1070,565 1214,573 1168,807 1024,790;1224,585 1416,599 1380,830 1183,809;1433,577 1633,579 1591,855 1391,833")),
 "upcoming": ("tpl-upcoming.png", quads("711,297 773,273 736,482 673,493;778,269 844,241 806,469 736,481;853,233 930,200 885,454 805,468;941,193 1041,150 979,440 890,454;1055,142 1174,88 1105,418 990,433;1185,77 1338,9 1261,385 1119,410;1353,5 1510,5 1440,350 1275,381;1527,5 1670,5 1670,312 1460,344;668,508 724,502 684,694 633,692;731,498 794,489 748,705 688,697;801,485 875,474 827,715 754,705;886,471 971,461 913,726 837,716;983,455 1097,437 1030,743 926,728;1110,434 1241,414 1167,761 1042,744;1255,408 1411,382 1326,782 1181,762;1430,377 1621,346 1524,808 1342,781;1590,344 1670,334 1670,827 1548,812")),
 "recommended": ("tpl-recommended.jpg", quads("563,240 655,215 625,348 535,372;690,170 772,145 745,325 662,350;783,120 875,90 845,295 752,322;892,62 981,27 933,318 841,342;1000,0 1117,0 1068,302 938,338;1135,0 1248,0 1228,272 1077,310;640,422 708,404 668,610 600,598;722,405 796,394 752,648 678,634;806,388 904,373 853,680 757,662;915,368 1036,349 975,696 848,681;1052,339 1197,316 1130,712 979,699;1213,312 1250,306 1250,690 1148,714")),
}
FIRST_BOTTOM = {"public-lists": 11, "upcoming": 8}

def to_wide(img):
    """Naar 1920x1080: brede ontwerpen schalen, de andere boven en onder bijsnijden."""
    w, h = img.size
    if w / h > 1.7:
        return img.resize((1920, 1080), Image.LANCZOS)
    img = img.resize((1920, round(h * 1920 / w)), Image.LANCZOS)
    top = 100 if w == 1536 else 62
    return img.crop((0, top, 1920, top + 1080))

def render(design, titles, style=None, out=None):
    name, qs = LAYOUT[design]
    original = Image.open(name).convert("RGB")
    k = 1920 / original.width
    original = original.resize((1920, round(original.height * k)), Image.LANCZOS)
    img = original
    flat = (360, 940) if design in ("top-rated", "trending", "popular", "new-releases", "top10") else (360, 620)
    if design == "upcoming":
        flat = (360, 760)
    if design == "public-lists":
        flat = (400, 560)
    for i, (q, t) in enumerate(zip(qs, titles)):
        pts = [(x * k, y * k) for x, y in q]
        reflect = design != "recommended" and i >= FIRST_BOTTOM.get(design, 0)
        if design == "top10":                   # logo van de titel boven het dienstlogo
            face = card(t, "logo", (360, 700))
            flat_card = Image.new("RGB", (360, 900), (8, 7, 6))
            flat_card.paste(face, (0, 0))
            img = place(img, pts, flat_card, True, 0.79)
        else:
            img = place(img, pts, card(t, style, flat), reflect, None)
    W, H = img.size
    if design == "top10":                       # oude spiegeltekst onder de kaarten weg
        m = Image.new("L", img.size, 0)
        ImageDraw.Draw(m).polygon([(x * k, y * k) for x, y in ((540, 830), (1500, 905), (1536, 1024), (540, 1024))], fill=240)
        img = Image.composite(Image.new("RGB", img.size), img, m.filter(ImageFilter.GaussianBlur(14)))
    if design == "recommended":                 # vervaging, lichtstreep en titel van het origineel
        o = original
        u = k / 1.5385
        fx = Image.new("L", (W, 1))
        fx.putdata([int(255 * min(1, max(0, (x / k - 520) / 520)) ** 1.4) for x in range(W)])
        fy = Image.new("L", (1, H))
        fy.putdata([int(255 * min(1, max(0, (760 - y / k) / 240))) for y in range(H)])
        m = ImageChops.multiply(fx.resize((W, H)), fy.resize((W, H)))
        img = Image.composite(img, Image.new("RGB", (W, H)), m.point(lambda v: int(v * 0.95)))
        line = Image.new("L", (W, H), 0)
        ImageDraw.Draw(line).line([(430 * k, 466 * k), (1248 * k, 290 * k)], fill=255, width=int(34 * u))
        img = Image.composite(ImageChops.lighter(img, o), img, line.filter(ImageFilter.GaussianBlur(9)))
        box = (0, int(290 * k), int(672 * k), int(478 * k))
        img.paste(ImageChops.lighter(img.crop(box), o.crop(box).point(lambda v: v if v > 90 else 0)), box[:2])
    os.makedirs("out", exist_ok=True)
    to_wide(img).save(f"out/{out or design}.jpg", quality=92)

# ---------------------------------------------------------------- regels per afbeelding
def trending_items():
    return listing("/trending/all/day", pages=2) + listing("/trending/all/week", pages=3)

def popular_items():
    p = {"sort_by": "popularity.desc", "vote_count.gte": 150}
    return alternate(listing("/discover/movie", "movie", 4, **{**p, "primary_release_date.lte": TODAY.isoformat()}),
                     listing("/discover/tv", "tv", 4, without_genres="16,10763,10764,10767", **p))

def make_trending():
    render("trending", choose(trending_items(), 5, "trending", logo=True), "logo")

def make_popular():
    render("popular", choose(popular_items(), 5, "popular", logo=True), "logo")

def make_new():
    since, now = (TODAY - dt.timedelta(days=NEW_DAYS)).isoformat(), TODAY.isoformat()
    films = listing("/discover/movie", "movie", 5, sort_by="popularity.desc", with_release_type="3|4",
                    **{"primary_release_date.gte": since, "primary_release_date.lte": now})
    series = listing("/discover/tv", "tv", 5, sort_by="popularity.desc", without_genres="16,10763,10764,10766,10767",
                     **{"first_air_date.gte": since, "first_air_date.lte": now})
    render("new-releases", choose(alternate(films, series), 6, "new", logo=True), "logo")

def make_upcoming():
    start, end = (TODAY + dt.timedelta(days=1)).isoformat(), (TODAY + dt.timedelta(days=365)).isoformat()
    films = listing("/discover/movie", "movie", 8, sort_by="popularity.desc",
                    **{"primary_release_date.gte": start, "primary_release_date.lte": end})
    series = listing("/discover/tv", "tv", 6, sort_by="popularity.desc", without_genres="16,10763,10764,10766,10767",
                     **{"first_air_date.gte": start, "first_air_date.lte": end})
    render("upcoming", choose(alternate(films, series), 17, "upcoming", pool=2))

def make_public():
    items = []
    if os.path.exists("lists.txt"):
        for row in open("lists.txt", encoding="utf-8"):
            m = None if row.startswith("#") else re.search(r"list/(\d+)", row)
            if m:
                try:
                    items += [(x.get("media_type", "movie"), x) for x in get(f"/list/{m.group(1)}").get("items", [])]
                except requests.HTTPError:
                    print("lijst niet gevonden:", m.group(1))
    items += alternate(listing("/movie/top_rated", "movie", 3), listing("/tv/top_rated", "tv", 3))
    items += popular_items()
    random.Random(f"lists-{SLOT}").shuffle(items)
    render("public-lists", choose(items, 17, "public", pool=1))

def make_top_rated():
    r = requests.get("https://datasets.imdbws.com/title.ratings.tsv.gz", timeout=180)
    r.raise_for_status()
    with gzip.open(io.BytesIO(r.content), "rt", encoding="utf-8") as f:
        good = {x["tconst"]: x["averageRating"] for x in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
                if float(x["averageRating"]) >= TOP_RATING and int(x["numVotes"]) >= TOP_VOTES}
    pool = []
    for kind in ("movie", "tv"):
        for sort in ("vote_average.desc", "vote_count.desc"):
            pool += listing(f"/discover/{kind}", kind, 8, sort_by=sort,
                            **{"vote_count.gte": 1000 if kind == "movie" else 500, "vote_average.gte": 7.8})
    found = []
    for kind, x in dict(((k, x["id"]), (k, x)) for k, x in pool).values():
        if not ok(x):
            continue
        imdb = get(f"/{kind}/{x['id']}/external_ids").get("imdb_id")
        if imdb in good:
            found.append((kind, {**x, "score": good[imdb]}))
    random.Random(f"top-{SLOT}").shuffle(found)
    five = choose(found, 5, "top", pool=1)
    render("top-rated", sorted(five, key=lambda t: float(t["score"])), "score")   # hoogste rechts in de gloed

# bekende originals per dienst, in de volgorde van de kaarten ('~' = serie)
ORIGINALS = [
 ("disney", "The Lion King:1994;~The Mandalorian:2019;Toy Story:1995;~Loki:2021;Frozen:2013;~Andor:2022;Encanto:2021;~WandaVision:2021;Moana:2016;Beauty and the Beast:1991;Up:2009;~Ahsoka:2023"),
 ("appletv", "~Ted Lasso:2020;~Severance:2022;~Slow Horses:2022;~The Morning Show:2019;Killers of the Flower Moon:2023;F1:2025;CODA:2021;~For All Mankind:2019;~Silo:2023;~Shrinking:2023;~Foundation:2021"),
 ("hbo", "~Chernobyl:2019;~Game of Thrones:2011;~The Last of Us:2023;~Succession:2018;~The Sopranos:1999;~House of the Dragon:2022;~The Wire:2002;~True Detective:2014;~The White Lotus:2021;~Band of Brothers:2001;~Euphoria:2019"),
 ("prime", "~The Boys:2019;~Reacher:2022;~The Terminal List:2022;~Fallout:2024;~The Marvelous Mrs. Maisel:2017;Sound of Metal:2020;~The Lord of the Rings: The Rings of Power:2022;~Tom Clancy's Jack Ryan:2018;Road House:2024;~The Wheel of Time:2021"),
 ("netflix", "~Adolescence:2025;~Stranger Things:2016;~The Crown:2016;~Wednesday:2022;~The Queen's Gambit:2020;~Money Heist:2017;~Ozark:2017;The Irishman:2019;~Narcos:2015;~The Witcher:2019;Extraction:2020;~Black Mirror:2011"),
]

def make_top10():
    cards = []
    for service, text in ORIGINALS:
        options = text.split(";")
        random.Random(f"{service}-{SLOT // len(options)}").shuffle(options)
        for step in range(len(options)):
            title, year = options[(SLOT + step) % len(options)].rsplit(":", 1)
            kind = "tv" if title.startswith("~") else "movie"
            title = title.lstrip("~")
            date = "first_air_date_year" if kind == "tv" else "primary_release_year"
            hits = get(f"/search/{kind}", query=title, **{date: year})["results"]
            exact = [h for h in hits if (h.get("title") or h.get("name", "")).lower() == title.lower()]
            if not hits:
                continue
            try:
                cards += choose([(kind, (exact or hits)[0])], 1, service, logo=True, anim=service == "disney")
                break
            except RuntimeError:
                continue
    if len(cards) != 5:
        raise RuntimeError("niet elke dienst gevuld")
    render("top10", cards)

# ---------------------------------------------------------------- aanbevelingen per profiel
NUVIO = "https://api.nuvio.tv"
NUVIO_KEY = "sb_publishable_1Clq8rlTVACkdcZuqr6_AD__xUUC_EN"

def nuvio(path, body, token=None):
    headers = {"apikey": NUVIO_KEY, **({"Authorization": "Bearer " + token} if token else {})}
    r = requests.post(NUVIO + path, json=body, headers=headers, timeout=60)
    r.raise_for_status()
    return r.json()

def tmdb_id(cid, kind):
    parts = cid.split(":")
    if parts[0] == "tmdb" and len(parts) > 1:
        return int(parts[1])
    if parts[0].startswith("tt"):
        hits = get(f"/find/{parts[0]}", external_source="imdb_id")[kind + "_results"]
        return hits[0]["id"] if hits else None

def make_recommended(profile, token):
    """Film telt vanaf 85% gekeken, serie vanaf 2 afleveringen."""
    watched = nuvio("/rest/v1/rpc/sync_pull_watched_items",
                    {"p_profile_id": profile, "p_page": 1, "p_page_size": 1000}, token)
    progress = nuvio("/rest/v1/rpc/sync_pull_watch_progress", {"p_profile_id": profile, "p_limit": 500}, token)
    rows = [(r, int(r.get("watched_at") or 0), True) for r in watched]
    rows += [(r, int(r.get("last_watched") or 0),
              int(r.get("position") or 0) >= 0.85 * (int(r.get("duration") or 0) or 10**12)) for r in progress]
    done, last, started = {}, {}, set()
    for r, when, finished in rows:
        cid = str(r.get("content_id") or "")
        kind = {"movie": "movie", "series": "tv", "tv": "tv"}.get(r.get("content_type"))
        if cid and kind:
            started.add((kind, cid))
            if finished:
                done.setdefault((kind, cid), set()).add((r.get("season"), r.get("episode")))
                last[kind, cid] = max(last.get((kind, cid), 0), when)
    seeds = sorted((k for k in done if k[0] == "movie" or len(done[k]) >= 2), key=lambda k: -last[k])
    seen = {(k, tmdb_id(c, k)) for k, c in started}
    score, items = {}, {}
    for n, (kind, cid) in enumerate(seeds[:25]):
        ident = tmdb_id(cid, kind)
        if not ident:
            continue
        for pos, x in enumerate(get(f"/{kind}/{ident}/recommendations")["results"]):
            if x.get("vote_average", 0) >= 6 and x.get("vote_count", 0) >= 150:
                items[kind, x["id"]] = (kind, x)
                score[kind, x["id"]] = score.get((kind, x["id"]), 0) + 0.93 ** n * (1 - pos / 40)
    found = [items[k] for k in sorted(items, key=lambda k: -score[k])] + popular_items()
    render("recommended", choose(found, 12, f"rec{profile}", blocked=seen), out=f"recommended-p{profile}")

def main():
    jobs = {"top-rated": make_top_rated, "new-releases": make_new, "trending": make_trending,
            "popular": make_popular, "public-lists": make_public, "upcoming": make_upcoming, "top10": make_top10}
    try:
        token = nuvio("/auth/v1/token?grant_type=password",
                      {"email": os.environ["NUVIO_EMAIL"], "password": os.environ["NUVIO_PASSWORD"]})["access_token"]
    except Exception as e:
        token = None
        print("Nuvio-login mislukt:", type(e).__name__)
    for p in PROFILES:
        jobs[f"recommended-p{p}"] = (lambda p=p: make_recommended(p, token))
    failed = []
    for name, job in jobs.items():
        try:
            if name.startswith("recommended") and not token:
                raise RuntimeError("geen login")
            job()
            print(name, "klaar", flush=True)
        except Exception as e:                  # oude afbeelding blijft staan
            failed.append(name)
            print(name, "mislukt:", type(e).__name__, str(e)[:80] if isinstance(e, RuntimeError) else "")
    if failed:
        raise SystemExit("Mislukt: " + ", ".join(failed))

if __name__ == "__main__":
    main()
