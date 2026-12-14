import atexit
import json
import os
import tempfile
import unittest
from pathlib import Path

_GLOBAL_TEST_TMP = tempfile.TemporaryDirectory()
atexit.register(_GLOBAL_TEST_TMP.cleanup)
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_GLOBAL_TEST_TMP.name, 'isolated_test.db')}"
os.environ["SKIP_AUTO_SYNC"] = "1"

from app import app, db, Cancion, Comentario, IdeaCancion
from services.catalog_service import (
    parse_cita_biblica,
    sort_songs,
    search_songs,
    search_songs_grouped,
    get_playlist_songs,
)
from services.tag_service import build_hierarchical_tags, get_child_tags
from export_to_json import export_data_to_json


REPO_ROOT = Path(__file__).resolve().parent.parent


class CatalogMediaIntegrityTests(unittest.TestCase):
    """Verifica la integridad física y de metadatos de data.json y static/media."""

    def setUp(self):
        with open(REPO_ROOT / "data.json", encoding="utf-8") as f:
            self.data = json.load(f)

    def test_all_referenced_media_exist_with_exact_case(self):
        media_dir = REPO_ROOT / "static" / "media"
        actual_files = set(os.listdir(media_dir))
        referenced = set()

        for song in self.data:
            sid = song.get("id")
            self.assertIsNotNone(sid)
            self.assertTrue(song.get("titulo"))
            self.assertTrue(song.get("categorias"), f"Faltan categorías en ID {sid}")
            self.assertTrue(song.get("tags"), f"Faltan etiquetas en ID {sid}")
            self.assertNotIn(
                song.get("descripcion"),
                ("Descripción de la obra.", "Descripción del canto.", "", None),
                f"Descripción placeholder en ID {sid}",
            )

            paths = []
            for field in ("audio", "letras_acordes", "partitura", "midi"):
                if song.get(field):
                    paths.append(song[field])
            for d in song.get("descargas") or []:
                if d.get("archivo"):
                    paths.append(d["archivo"])

            for rel_path in paths:
                self.assertTrue(rel_path.startswith("media/"), f"Ruta inválida {rel_path}")
                fname = rel_path[len("media/"):]
                self.assertIn(
                    fname,
                    actual_files,
                    f"Archivo faltante o con diferencia de mayúsculas en Linux: {rel_path} (ID {sid})",
                )
                referenced.add(fname)

        unreferenced = actual_files - referenced - {"README.md"}
        self.assertEqual(unreferenced, set(), f"Archivos huérfanos en static/media: {unreferenced}")

    def test_mp3_files_have_valid_mpeg_headers(self):
        media_dir = REPO_ROOT / "static" / "media"
        for fname in os.listdir(media_dir):
            if fname.lower().endswith(".mp3"):
                with open(media_dir / fname, "rb") as f:
                    header = f.read(12)
                self.assertNotIn(
                    b"ftyp",
                    header,
                    f"El archivo {fname} tiene cabecera MP4/3GP en vez de MP3 real",
                )


class ServicesAndSortingTests(unittest.TestCase):
    """Verifica el parser bíblico, jerarquía de etiquetas y algoritmos de ordenamiento."""

    def test_parse_cita_biblica_accented_and_abbreviated(self):
        self.assertEqual(parse_cita_biblica("Génesis 1, 1"), (1, 1, 1))
        self.assertEqual(parse_cita_biblica("Gn 32, 7 - 33, 4"), (1, 32, 7))
        self.assertEqual(parse_cita_biblica("Salmo 51 (50)"), (23, 51, 0))
        self.assertEqual(parse_cita_biblica("Isaías 53, 4"), (29, 53, 4))
        self.assertEqual(parse_cita_biblica("Mt 13, 44"), (47, 13, 44))
        self.assertEqual(parse_cita_biblica("1 Corintios 13, 4"), (53, 13, 4))
        self.assertEqual(parse_cita_biblica("Ap 19, 11 - 16"), (73, 19, 11))

    def test_hierarchical_tags_canonical_order(self):
        tags = {
            "Cantos Bíblicos: Apocalipsis",
            "Cantos Bíblicos: Evangelios",
            "Cantos Bíblicos: Salmos",
            "Cantos Bíblicos: Génesis",
        }
        _, tree = build_hierarchical_tags(tags)
        ordered_names = [item["name"] for item in tree["Cantos Bíblicos"]]
        self.assertEqual(ordered_names, ["Génesis", "Salmos", "Evangelios", "Apocalipsis"])

    def test_chronological_sort_tie_breaks_alphabetically_az(self):
        s1 = Cancion(id=1, titulo="Zeta", anio=2025, mes=7, dia=28)
        s2 = Cancion(id=2, titulo="Alfa", anio=2025, mes=7, dia=28)
        s3 = Cancion(id=3, titulo="Reciente", anio=2026, mes=1, dia=1)
        ordered = sort_songs([s1, s2, s3], sort_by="cronologico")
        self.assertEqual([s.titulo for s in ordered], ["Reciente", "Alfa", "Zeta"])

    def test_lyrics_fulltext_search_and_title_priority(self):
        s_lyrics_only = Cancion(
            id=1,
            titulo="Cristo en Todas las Almas",
            musica="Autor",
            letras_json=json.dumps({"sincronizada": False, "lineas": [{"t": None, "text": "De rodillas, Señor, ante el sagrario"}]}),
        )
        s_title = Cancion(
            id=2,
            titulo="Señor, ten Piedad",
            musica="Autor",
        )
        titles, related, _ = search_songs_grouped([s_lyrics_only, s_title], "Señor")
        self.assertEqual([s.titulo for s in titles], ["Señor, ten Piedad"])
        self.assertEqual(len(related), 1)
        self.assertEqual(related[0]["obra"].titulo, "Cristo en Todas las Almas")
        self.assertIn("Letra:", related[0]["hint"])


class RoutesAndAdminWorkflowTests(unittest.TestCase):
    """Pruebas integrales de rutas públicas, filtros AJAX, administración y persistencia."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.json_path = os.path.join(self.tmpdir.name, "test_data.json")

        app.config["TESTING"] = True
        app.config["ADMIN_PASSWORD"] = "secret123"

        with app.app_context():
            db.drop_all()
            db.create_all()
            from sincronizar_canciones import sincronizar_canciones_desde_json
            sincronizar_canciones_desde_json(app, json_path=str(REPO_ROOT / "data.json"), quiet=True)
            idea = IdeaCancion(titulo="Idea vinculada", estado="lista", cancion_id=1)
            db.session.add(idea)
            db.session.commit()

        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def test_public_routes_and_all_37_songs_render(self):
        for url in ("/health", "/healthz", "/", "/composiciones", "/arreglos", "/todos", "/listas"):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Fallo en {url}")

        # Verificar que todos los botones de orden tengan data-sort definido
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-sort="cronologico"', home_html)
        self.assertIn('data-sort="alfabetico"', home_html)

        # Renderizar las 37 canciones tanto por slug amigable (/cancion/<slug>) como por redirección 301 desde /composicion/<id>
        with app.app_context():
            pairs = [(c.id, c.slug) for c in Cancion.query.all()]
        self.assertEqual(len(pairs), 37)
        for cid, slug in pairs:
            r_legacy = self.client.get(f"/composicion/{cid}")
            self.assertEqual(r_legacy.status_code, 301)
            self.assertTrue(r_legacy.headers["Location"].endswith(f"/cancion/{slug}"))

            resp = self.client.get(f"/cancion/{slug}")
            self.assertEqual(resp.status_code, 200, f"Fallo en /cancion/{slug}")

    def test_zip_bundle_download(self):
        import zipfile, io
        resp = self.client.post(
            "/cancion/el-tesoro/descargar-zip",
            data={
                "archivos": [
                    "media/El Tesoro-Soprano.pdf",
                    "media/El Tesoro-Alto.pdf",
                    "../../etc/passwd",  # debe ser ignorado por validación de whitelist
                ]
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(resp.data))
        self.assertEqual(sorted(zf.namelist()), ["El Tesoro-Alto.pdf", "El Tesoro-Soprano.pdf"])

    def test_tag_intersection_and_filter_endpoint(self):
        # En Cantos Bíblicos hay tanto Composiciones como Arreglos (ej. El Tesoro y Mi Buen Pastor son solo Arreglo)
        resp_all = self.client.get("/filter?context=tag&tag_name=Cantos%20B%C3%ADblicos&categoria=todas&sort_by=canonico")
        self.assertEqual(resp_all.status_code, 200)
        count_all = int(resp_all.headers["X-Song-Count"])

        resp_arr = self.client.get("/filter?context=tag&tag_name=Cantos%20B%C3%ADblicos&categoria=Arreglo&sort_by=canonico")
        self.assertEqual(resp_arr.status_code, 200)
        count_arr = int(resp_arr.headers["X-Song-Count"])
        self.assertGreater(count_all, count_arr)
        self.assertGreater(count_arr, 0)

        # Verificar que no se cuelen obras ajenas a Cantos Bíblicos (ej. Kyrie)
        self.assertNotIn("Kyrie", resp_arr.get_data(as_text=True))

    def test_login_safe_next_and_kanban_preserves_cancion_id(self):
        # Bloquear open-redirect externo
        resp_ext = self.client.post("/login", data={"password": "secret123", "next": "//evil.example.com"})
        self.assertEqual(resp_ext.status_code, 302)
        self.assertEqual(resp_ext.headers["Location"], "/")

        # Permitir redirección interna segura
        resp_int = self.client.post("/login", data={"password": "secret123", "next": "/admin/ideas"})
        self.assertEqual(resp_int.status_code, 302)
        self.assertEqual(resp_int.headers["Location"], "/admin/ideas")

        # Mover una idea a 'mitad' sin enviar cancion_id NO debe borrar cancion_id
        with app.app_context():
            idea = IdeaCancion.query.first()
            idea_id = idea.id
            self.assertEqual(idea.cancion_id, 1)

        self.client.post(f"/admin/ideas/{idea_id}/update", data={"estado": "mitad"})
        with app.app_context():
            idea_after = db.session.get(IdeaCancion, idea_id)
            self.assertEqual(idea_after.estado, "mitad")
            self.assertEqual(idea_after.cancion_id, 1)

    def test_comments_and_honeypot(self):
        # Honeypot lleno -> ignorado
        self.client.post("/composicion/1/add_comment", data={"autor": "Bot", "contenido": "Spam", "website": "http://spam"})
        with app.app_context():
            self.assertEqual(Comentario.query.count(), 0)

        # Comentario legítimo -> guardado
        self.client.post("/composicion/1/add_comment", data={"autor": "Juan", "contenido": "Hermoso canto"})
        with app.app_context():
            self.assertEqual(Comentario.query.count(), 1)

    def test_export_to_json_preserves_all_fields(self):
        export_data_to_json(app, json_path=self.json_path)
        with open(self.json_path, encoding="utf-8") as f:
            exported = json.load(f)
        self.assertEqual(len(exported), 37)
        tesoro = next(c for c in exported if c["id"] == 37)
        self.assertTrue(tesoro.get("ensambles"))
        self.assertTrue(tesoro.get("descargas"))
        self.assertTrue(tesoro.get("letras"))

    def test_admin_edit_and_create_without_metadata_loss(self):
        from unittest.mock import patch
        self.client.post("/login", data={"password": "secret123"})

        with patch("app.write_catalog_json_atomic", side_effect=lambda songs: export_data_to_json(app, json_path=self.json_path)):
            # Editar El Tesoro (ID 37) y verificar que ensambles, descargas, tipo y tipo_pdf se conserven intactos
            resp = self.client.post(
                "/composicion/37/edit",
                data={
                    "titulo": "El Tesoro",
                    "musica": "Juan Pablo Rojas",
                    "letra": "Mt 13, 44",
                    "adaptacion": "Juan Pablo Rojas",
                    "arreglo": "Felipe Rodríguez y Juan Pablo Rojas",
                    "idioma": "Español",
                    "dia": "14",
                    "mes": "11",
                    "anio": "2026",
                    "descripcion": "Canto sobre la parábola del tesoro escondido.",
                    "tipo": "local",
                    "tipo_pdf": "partitura",
                    "audio": "media/El Tesoro.mp3",
                    "letras_acordes": "media/El Tesoro.pdf",
                    "partitura": "media/El Tesoro.musicxml",
                    "midi": "media/El Tesoro.mid",
                    "tags": "Cantos Bíblicos: Evangelios",
                    "categorias": "Arreglo",
                },
            )
            self.assertEqual(resp.status_code, 302)

            with open(self.json_path, encoding="utf-8") as f:
                after_edit = json.load(f)
            tesoro = next(c for c in after_edit if c["id"] == 37)
            self.assertEqual(tesoro["tipo"], "local")
            self.assertEqual(tesoro["tipo_pdf"], "partitura")
            self.assertTrue(len(tesoro.get("ensambles", [])) >= 4)
            self.assertTrue(len(tesoro.get("descargas", [])) >= 15)

            # Crear una nueva obra desde /admin/nueva
            resp_new = self.client.post(
                "/admin/nueva",
                data={
                    "titulo": "Canto Nuevo de Prueba",
                    "musica": "Felipe Rodríguez",
                    "idioma": "Español",
                    "anio": "2026",
                    "tipo": "local",
                    "tipo_pdf": "letras_acordes",
                    "tags": "Virgen María",
                    "categorias": "Composición",
                },
            )
            self.assertEqual(resp_new.status_code, 302)
            with app.app_context():
                self.assertEqual(Cancion.query.count(), 38)

    def test_api_letras_and_404(self):
        resp_ok = self.client.get("/api/letras/1")
        self.assertEqual(resp_ok.status_code, 200)
        payload = resp_ok.get_json()
        self.assertEqual(payload["id"], 1)
        self.assertTrue(payload["letras"]["sincronizada"])

        resp_404 = self.client.get("/esta-pagina-no-existe")
        self.assertEqual(resp_404.status_code, 404)
        self.assertIn("404", resp_404.get_data(as_text=True))

    def test_phase2_tags_header_and_og_cards(self):
        with app.app_context():
            sfj = db.session.get(Cancion, 29)
            vdc = db.session.get(Cancion, 34)
            lpdc = db.session.get(Cancion, 16)
            self.assertEqual(sfj.tags, ["Santos"])
            self.assertEqual(vdc.tags, ["Virgen María", "Tiempos Litúrgicos: Tiempo Ordinario"])
            self.assertEqual(lpdc.tipo_pdf, "partitura")

        # Header directo (modo claro/oscuro + iniciar sesión sin ruedita), Todas por defecto, mm:ss y og:image
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="header-theme-btn"', home_html)
        self.assertIn("Iniciar sesión", home_html)
        self.assertIn('property="og:image"', home_html)
        self.assertIn("Todas las Canciones", home_html)
        self.assertIn("37 obras", home_html)
        self.assertIn("4:24", home_html)  # Duración mm:ss de El Tesoro

        detail_html = self.client.get("/cancion/el-tesoro").get_data(as_text=True)
        self.assertIn("/og/cancion/el-tesoro.png", detail_html)
        self.assertIn('id="detail-waveform-card"', detail_html)
        self.assertIn('id="obra-tabs-bar"', detail_html)

        for og_url in ("/og/catalogo.png", "/og/cancion/el-tesoro.png"):
            r_og = self.client.get(og_url)
            self.assertEqual(r_og.status_code, 200)
            self.assertEqual(r_og.mimetype, "image/png")
            self.assertTrue(r_og.data.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_musicxml_transposer_score_sync_and_guitar_chords_apis(self):
        import xml.etree.ElementTree as ET

        # 1. MusicXML original vs +2 semitonos en El Tesoro (incluye Clarinete en Sib P1 + partes en Do P2)
        r0 = self.client.get("/api/partitura/el-tesoro?semitones=0")
        r2 = self.client.get("/api/partitura/el-tesoro?semitones=2&download=1")
        self.assertEqual(r0.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertIn("el-tesoro_+2st.musicxml", r2.headers.get("Content-Disposition", ""))

        root0 = ET.fromstring(r0.data)
        root2 = ET.fromstring(r2.data)
        p1_f0 = int(root0.find(".//part[@id='P1']//key/fifths").text)
        p1_f2 = int(root2.find(".//part[@id='P1']//key/fifths").text)
        p2_f0 = int(root0.find(".//part[@id='P2']//key/fifths").text)
        p2_f2 = int(root2.find(".//part[@id='P2']//key/fifths").text)
        self.assertEqual((p1_f0, p1_f2), (-1, 1))
        self.assertEqual((p2_f0, p2_f2), (-3, -1))

        # 2. Sincronización Partitura <-> Audio
        r_sync = self.client.get("/api/score-sync/himno-a-la-virgen-del-carmen")
        self.assertEqual(r_sync.status_code, 200)
        sync_data = r_sync.get_json()
        self.assertEqual(sync_data["total_measures"], 143)
        self.assertGreater(len(sync_data["measures"]), 100)
        self.assertAlmostEqual(sync_data["offset"], 0.302, places=2)

        # 3. Extracción de acordes de guitarra (2 columnas + cejillo original + PDF partitura -> 404)
        r_chords = self.client.get("/api/acordes/el-sembrador")
        self.assertEqual(r_chords.status_code, 200)
        chord_data = r_chords.get_json()
        self.assertTrue(chord_data["has_chords"])
        self.assertTrue(any(ln["type"] == "chords" for ln in chord_data["lines"]))

        r_sfj = self.client.get("/api/acordes/himno-a-san-francisco-javier").get_json()
        self.assertTrue(r_sfj["two_columns"])
        self.assertEqual(len(r_sfj["columns"]), 2)
        for ln in r_sfj["lines"]:
            if ln["type"] == "lyric":
                self.assertNotIn("Solsus4", ln["text"])

        r_esau = self.client.get("/api/acordes/esau-y-jacob").get_json()
        self.assertEqual(r_esau["orig_capo"], 2)

        # Respuesta gzip ultrarrápida desde caché persistente de partituras
        r_gz = self.client.get("/api/partitura/santo?semitones=-3", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(r_gz.status_code, 200)
        self.assertEqual(r_gz.headers.get("Content-Encoding"), "gzip")

        self.assertEqual(self.client.get("/api/acordes/santo").status_code, 404)
        self.assertEqual(self.client.get("/api/acordes/la-palabra-de-dios-crucificada").status_code, 404)

    def test_liturgical_calendar_chile_and_song_matching(self):
        import datetime
        from services.calendar_service import compute_easter, get_liturgical_day, match_songs_for_day

        self.assertEqual(compute_easter(2026), datetime.date(2026, 4, 5))
        self.assertEqual(compute_easter(2027), datetime.date(2027, 3, 28))

        # Virgen del Carmen (16 julio - Solemnidad en Chile)
        d_carmen = get_liturgical_day(datetime.date(2026, 7, 16))
        self.assertEqual(d_carmen["ambito"], "Chile")
        self.assertIn("Carmen", d_carmen["titulo"])
        self.assertTrue(d_carmen["rubricas"]["gloria"])

        # Miércoles de Ceniza 2027 -> sin Gloria ni Aleluya
        d_ceniza = get_liturgical_day(datetime.date(2027, 2, 10))
        self.assertEqual(d_ceniza["tiempo"], "Cuaresma")
        self.assertFalse(d_ceniza["rubricas"]["gloria"])
        self.assertFalse(d_ceniza["rubricas"]["aleluya"])

        # Anunciación en Jueves Santo 2027 (25 mar) -> trasladada al lunes 5 de abril de 2027
        d_jueves_santo = get_liturgical_day(datetime.date(2027, 3, 25))
        self.assertIn("Jueves Santo", d_jueves_santo["titulo"])
        d_anunc_trasl = get_liturgical_day(datetime.date(2027, 4, 5))
        self.assertIn("Anunciación", d_anunc_trasl["titulo"])

        with app.app_context():
            songs = Cancion.query.all()
            m_carmen = match_songs_for_day(d_carmen, songs)
            self.assertEqual(m_carmen["propios"][0]["obra"].titulo, "Himno a la Virgen del Carmen")

            d_sfj = get_liturgical_day(datetime.date(2026, 12, 3))
            m_sfj = match_songs_for_day(d_sfj, songs)
            self.assertEqual(m_sfj["propios"][0]["obra"].titulo, "Himno a San Francisco Javier")

            # II Domingo de Adviento (6 dic 2026): Adviento puro separado de la devoción del Mes de María
            d_adv2 = get_liturgical_day(datetime.date(2026, 12, 6))
            m_adv2 = match_songs_for_day(d_adv2, songs)
            self.assertEqual([it["obra"].titulo for it in m_adv2["tiempo"]], ["Ven Señor Jesús"])
            self.assertGreater(len(m_adv2["devocion_maria"]), 0)

        r_cal = self.client.get("/calendario?fecha=2026-07-16")
        self.assertEqual(r_cal.status_code, 200)
        cal_html = r_cal.get_data(as_text=True)
        self.assertIn("Nuestra Señora del Carmen", cal_html)
        self.assertIn("Himno a la Virgen del Carmen", cal_html)

    def test_phase5_playlists_multirest_metadata_and_brand_logo(self):
        # 1. API de listas completas (/api/playlist): catálogo total y orden canónico de Santa Misa
        r_all = self.client.get("/api/playlist")
        self.assertEqual(r_all.status_code, 200)
        p_all = r_all.get_json()
        self.assertEqual(p_all["total_songs"], 37)
        self.assertEqual(p_all["playable_count"], 34)
        self.assertTrue(p_all["total_duration"])
        self.assertTrue(all(t.get("audioUrl") and t.get("slug") for t in p_all["tracks"]))

        r_misa = self.client.get("/api/playlist?tag=Santa%20Misa")
        self.assertEqual(r_misa.status_code, 200)
        p_misa = r_misa.get_json()
        self.assertEqual(p_misa["title"], "Santa Misa")
        self.assertEqual(p_misa["playable_count"], 4)
        # Verificar orden canónico litúrgico del Ordinario: Señor ten Piedad (Kyrie) -> Santo -> Cordero de Dios
        misa_slugs = [t["slug"] for t in p_misa["tracks"]]
        self.assertLess(misa_slugs.index("kyrie"), misa_slugs.index("santo"))
        self.assertLess(misa_slugs.index("santo"), misa_slugs.index("cordero-nortino"))

        # 2. Vistas /listas y /tag/<name> con botones de reproducción directa, aleatorio y + Cola
        listas_html = self.client.get("/listas").get_data(as_text=True)
        self.assertIn("js-play-playlist", listas_html)
        self.assertIn("Reproducir todo", listas_html)
        self.assertIn("tag-pill-combo", listas_html)
        self.assertIn('id="fp-shuffle-btn"', listas_html)
        self.assertIn('id="fp-repeat-btn"', listas_html)
        self.assertIn('class="brand-mark-svg"', listas_html)
        self.assertIn('class="brand-subtitle"', listas_html)

        tag_html = self.client.get("/tag/Santa%20Misa").get_data(as_text=True)
        self.assertIn("Reproducir lista", tag_html)
        self.assertIn("btn-shuffle-all", tag_html)
        self.assertIn("btn-append-all", tag_html)

        # 3. Ficha de obra: metadata esencial + popover desplegable + silencios multicompás por sección
        obra_html = self.client.get("/cancion/el-tesoro").get_data(as_text=True)
        self.assertIn('id="obra-meta-trigger"', obra_html)
        self.assertIn('id="obra-meta-popover"', obra_html)
        self.assertIn('class="obra-ficha-grid"', obra_html)
        self.assertIn('id="toggle-multirest-btn"', obra_html)
        self.assertIn("recomputeSmartMultirests", obra_html)
        self.assertIn("parseXmlSectionMeta", obra_html)


class SecurityAndPrivacyHardeningTests(unittest.TestCase):
    """Verifica defensas de seguridad (CSRF, rate limit, cabeceras, ZIP DoS, sanitización XSS) y privacidad."""

    def setUp(self):
        app.config["TESTING"] = True
        app.config["ADMIN_PASSWORD"] = "StrongTestPass!2026"
        app.config["CSRF_ENABLED_IN_TESTS"] = False
        app.config["RATE_LIMIT_ENABLED_IN_TESTS"] = False
        from app import _RATE_LIMIT_BUCKETS
        _RATE_LIMIT_BUCKETS.clear()

        with app.app_context():
            db.drop_all()
            db.create_all()
            from sincronizar_canciones import sincronizar_canciones_desde_json
            sincronizar_canciones_desde_json(app, json_path=str(REPO_ROOT / "data.json"), quiet=True)

        self.client = app.test_client()

    def tearDown(self):
        app.config["CSRF_ENABLED_IN_TESTS"] = False
        app.config["RATE_LIMIT_ENABLED_IN_TESTS"] = False
        from app import _RATE_LIMIT_BUCKETS
        _RATE_LIMIT_BUCKETS.clear()
        with app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_security_headers_and_zero_google_fonts_leak(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("frame-ancestors 'self'", resp.headers.get("Content-Security-Policy", ""))

        html_body = resp.get_data(as_text=True)
        self.assertNotIn("fonts.googleapis.com", html_body)
        self.assertNotIn("fonts.gstatic.com", html_body)
        self.assertIn("sha384-", html_body)

    def test_csrf_protection_blocks_forged_posts_and_allows_valid_token(self):
        import re
        app.config["CSRF_ENABLED_IN_TESTS"] = True

        # POST sin token CSRF -> rechazado con 400
        r_forged = self.client.post("/composicion/1/add_comment", data={"autor": "X", "contenido": "Y"})
        self.assertEqual(r_forged.status_code, 400)

        # Obtener token CSRF real desde GET /login y autenticar legítimamente
        login_page = self.client.get("/login").get_data(as_text=True)
        m = re.search(r'name="csrf_token"\s+value="([a-f0-9]+)"', login_page)
        self.assertIsNotNone(m)
        token = m.group(1)

        r_ok = self.client.post("/login", data={"password": "StrongTestPass!2026", "csrf_token": token})
        self.assertEqual(r_ok.status_code, 302)

        # /logout por GET debe rechazarse (405 Method Not Allowed)
        self.assertEqual(self.client.get("/logout").status_code, 405)

    def test_login_rate_limiting_blocks_brute_force(self):
        app.config["RATE_LIMIT_ENABLED_IN_TESTS"] = True
        for _ in range(5):
            r = self.client.post("/login", data={"password": "wrong"})
            self.assertEqual(r.status_code, 200)

        # El 6.º intento seguido debe devolver 429 Too Many Requests incluso con contraseña válida
        r_blocked = self.client.post("/login", data={"password": "StrongTestPass!2026"})
        self.assertEqual(r_blocked.status_code, 429)

    def test_zip_download_deduplicates_repeated_files_against_oom(self):
        import zipfile, io
        repeated = ["media/El Tesoro-Soprano.pdf"] * 250
        resp = self.client.post("/cancion/el-tesoro/descargar-zip", data={"archivos": repeated})
        self.assertEqual(resp.status_code, 200)
        zf = zipfile.ZipFile(io.BytesIO(resp.data))
        self.assertEqual(zf.namelist(), ["El Tesoro-Soprano.pdf"])

    def test_youtube_sanitizer_and_nocookie_embeds(self):
        from app import sanitize_youtube_embed
        self.assertIsNone(sanitize_youtube_embed("<script>alert(1)</script>"))
        self.assertIsNone(sanitize_youtube_embed('<iframe src="https://evil.example.com/embed/12345678901"></iframe>'))

        clean = sanitize_youtube_embed(
            '<iframe src="https://www.youtube.com/embed/oG8oZuy1bd4?si=TRACKING123" title="El Tesoro"></iframe>'
        )
        self.assertIn("https://www.youtube-nocookie.com/embed/oG8oZuy1bd4", clean)
        self.assertNotIn("si=", clean)
        self.assertIn('loading="lazy"', clean)

        # Cantamus web deshabilitado por defecto en producción / entorno estándar
        self.assertEqual(self.client.get("/cantamus").status_code, 404)


if __name__ == "__main__":
    unittest.main()
