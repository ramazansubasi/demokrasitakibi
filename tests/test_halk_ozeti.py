"""Halk Özeti motoru testleri. Gerçek bir model gerekmez: sağlayıcılar sahte."""
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from demokrasitakibi import cli
from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Karar
from demokrasitakibi.ozet import (AnthropicSaglayici, HalkOzetiMotoru, OllamaSaglayici, OpenAIUyumluSaglayici,
                                  SaglayiciHatasi, ZincirSaglayici, ortamdan)
from demokrasitakibi.ozet import denetim, istem
from demokrasitakibi.topla import topla

TUZLA_METNI = (
    "KARAR TARİHİ 09.10.2026 KARAR NO 136 KARAR KONUSU “Park alanı” "
    "İlçemiz Şifa Mahallesi Gül Sokağı üzerindeki 1195 ada 15 parselde bulunan 2.400 m² alanın "
    "Şifa Parkı olarak düzenlenmesine, işin 2027 yılı yatırım programına alınmasına "
    "oybirliği ile karar verildi. Başvuru sahibi Orhanlı Mahallesi sakinidir."
)
IBB_METNI = (
    "Fatih İlçesi, Karagümrük Mahallesi, 2345 ada 7 parsele ilişkin 1/1000 ölçekli uygulama imar planı "
    "değişikliği teklifi. Parselde bina yüksekliği 5 kattan 8 kata çıkarılmıştır. Oy çokluğu ile kabul edildi."
)


class Sahte:
    """Sırayla verilen yanıtları döndüren sağlayıcı; aldığı istemleri saklar."""

    ad, model = "sahte", "sahte-1"

    def __init__(self, *yanitlar):
        self.yanitlar = list(yanitlar)
        self.istemler = []

    def uret(self, sistem, istem_metni, sema):
        self.istemler.append(istem_metni)
        y = self.yanitlar.pop(0)
        if isinstance(y, Exception):
            raise y
        return y if isinstance(y, str) else json.dumps(y, ensure_ascii=False)


def yanit(ozet, mahalleler=(), belirsiz=False):
    return {"ozet": ozet, "mahalleler": [{"ilce": i, "mahalle": m} for i, m in mahalleler],
            "ozet_belirsiz": belirsiz}


IYI_OZET = ("Şifa Mahallesi'ndeki Gül Sokağı'nda 1195 ada 15 parseldeki 2.400 m²'lik alan Şifa Parkı olacak. "
            "Park 2027 yatırım programına alındı; karar oybirliğiyle verildi.")


def tuzla_karari(**kw):
    return Karar(belediye="istanbul-tuzla", kaynak_id="t1", tarih="2026-10-09", karar_no=136,
                 metin=TUZLA_METNI, mahalleler=["Şifa"], kaynak_url="https://tuzla.bel.tr/k/136", **kw)


# --- motor ----------------------------------------------------------------

def test_somut_ozet_kabul_edilir_ve_mahalle_dogrulanir():
    s = Sahte(yanit(IYI_OZET, [("", "Şifa"), ("", "Postane")]))
    k = tuzla_karari()
    sonuc = HalkOzetiMotoru(s).uygula(k)
    # Postane metinde geçmiyor: eklenmez, uyarı düşülür
    assert sonuc.durum == "uyarili"
    assert any("Postane" in u for u in sonuc.uyarilar)
    assert k.halk_ozeti == IYI_OZET
    assert k.mahalleler == ["Şifa"]
    assert k.ozet_bilgi["istem_surumu"] == istem.ISTEM_SURUMU
    assert k.ozet_bilgi["kaynak_url"] == "https://tuzla.bel.tr/k/136"
    # istem kararın künyesini, aday mahalleleri ve metni içerir
    assert "Karar no: 136" in s.istemler[0] and "Şifa" in s.istemler[0] and "Gül Sokağı" in s.istemler[0]


def test_uydurma_sayi_geri_bildirilir_ve_duzeltilir():
    uydurma = yanit("Gül Sokağı'na 3.000 m²'lik park yapılacak. Park 2027'de açılacak.", [("", "Şifa")])
    s = Sahte(uydurma, yanit(IYI_OZET, [("", "Şifa")]))
    sonuc = HalkOzetiMotoru(s).ozetle(tuzla_karari())
    assert sonuc.durum == "tamam" and sonuc.deneme == 2
    assert "3.000" in s.istemler[1] and "ÖNCEKİ YANITINDAKİ SORUNLAR" in s.istemler[1]


def test_duzelmeyen_uydurma_kaydedilmez():
    uydurma = yanit("Gül Sokağı'na 3.000 m²'lik park yapılacak. Herkes kullanabilecek.")
    k = tuzla_karari()
    sonuc = HalkOzetiMotoru(Sahte(uydurma, uydurma)).uygula(k)
    assert sonuc.durum == "reddedildi"
    assert k.halk_ozeti == "" and k.ozet_bilgi["durum"] == "reddedildi"


def test_muglak_ozet_isaretlenir():
    muglak = yanit("Mahalleye yeni bir park ya da oyun alanı yapılması kararlaştırıldı. Çeşitli işler yapılacak.")
    k = tuzla_karari()
    sonuc = HalkOzetiMotoru(Sahte(muglak, muglak)).uygula(k)
    assert sonuc.durum == "uyarili" and sonuc.deneme == 2
    assert k.ozet_belirsiz is True


def test_metin_yoksa_modele_gidilmez():
    s = Sahte()
    sonuc = HalkOzetiMotoru(s).ozetle(Karar(belediye="istanbul-sultangazi", kaynak_id="x", metin=""))
    assert sonuc.durum == "metin_yok" and s.istemler == []


def test_gecersiz_json_yeniden_istenir():
    s = Sahte("bu bir JSON değil", yanit(IYI_OZET, [("", "Şifa")]))
    assert HalkOzetiMotoru(s).ozetle(tuzla_karari()).durum == "tamam"


def test_sunucu_hatasi():
    sonuc = HalkOzetiMotoru(Sahte(SaglayiciHatasi("bağlantı reddedildi"))).ozetle(tuzla_karari())
    assert sonuc.durum == "hata" and "bağlantı" in sonuc.uyarilar[0]


def test_buyuksehir_kararinda_ilce_ve_mahalle():
    oz = ("Fatih'in Karagümrük Mahallesi'ndeki 2345 ada 7 parselde bina yüksekliği 5 kattan 8 kata çıktı. "
          "Karar oy çokluğuyla alındı.")
    k = Karar(belediye="istanbul-ibb", kaynak_id="i1", metin=IBB_METNI)
    sonuc = HalkOzetiMotoru(Sahte(yanit(oz, [("Fatih", "Karagümrük"), ("Kadıköy", "Moda")]))).uygula(k)
    assert k.mahalleler == ["Fatih/Karagümrük"]
    assert any("Kadıköy/Moda" in u for u in sonuc.uyarilar)


# --- denetim --------------------------------------------------------------

def test_sayi_denetimi():
    assert denetim.uydurma_sayilar("2.400 m² ve 1195 ada", "1195 ada 2400 m2") == []
    assert denetim.uydurma_sayilar("09.10.2026 tarihli", "tarih 2026-10-09") == []
    assert denetim.uydurma_sayilar("5 yıllığına 750.000 TL", "5 yıl süreyle") == ["750.000"]


def test_json_artigi_reddedilir():
    bozuk = yanit(IYI_OZET + "”, “mahalleler”: [], “ilce” :")
    sonuc = HalkOzetiMotoru(Sahte(bozuk, bozuk)).ozetle(tuzla_karari())
    assert sonuc.durum == "reddedildi" and "JSON" in sonuc.uyarilar[0]


def test_cumle_sayimi():
    assert len(denetim.cumleler(IYI_OZET)) == 2
    assert len(denetim.cumleler("Gül Sokağı'na 2.400 m²'lik park yapılacak.")) == 1


def test_uzun_metin_basi_ve_sonu_korunur():
    m = "BAŞ " + "x" * 30000 + " SON: oybirliği ile karar verildi."
    k = istem.metni_kisalt(m, 1000)
    assert k.startswith("BAŞ") and k.endswith("karar verildi.") and len(k) < 1100


# --- sağlayıcılar (sahte HTTP sunucusu) -----------------------------------

@pytest.fixture
def sunucu():
    alinan = []
    cevaplar = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            govde = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            alinan.append((self.path, dict(self.headers), govde))
            kod, veri = cevaplar.get(self.path, (404, {"error": "yok"}))
            b = json.dumps(veri).encode()
            self.send_response(kod)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", alinan, cevaplar
    srv.shutdown()


def test_ollama_istegi(sunucu):
    adres, alinan, cevaplar = sunucu
    cevaplar["/api/chat"] = (200, {"message": {"content": "<think>düşünce</think>{\"ozet\": \"x\"}"}})
    s = OllamaSaglayici(model="gemma3:12b", adres=adres, dusun=False)
    assert s.uret("sistem", "istem", istem.SEMA) == '{"ozet": "x"}'
    _, _, g = alinan[0]
    assert g["model"] == "gemma3:12b" and g["stream"] is False and g["think"] is False
    assert g["format"] == istem.SEMA and g["options"] == {"temperature": 0, "num_ctx": 8192}
    assert g["messages"][0] == {"role": "system", "content": "sistem"}


def test_openai_uyumlu_istegi(sunucu):
    adres, alinan, cevaplar = sunucu
    cevaplar["/v1/chat/completions"] = (200, {"choices": [{"message": {"content": "```json\n{}\n```"}}]})
    s = OpenAIUyumluSaglayici(model="qwen3-8b", adres=adres + "/v1", anahtar="gizli")
    assert s.uret("s", "i", istem.SEMA) == "{}"
    _, basliklar, g = alinan[0]
    assert basliklar["Authorization"] == "Bearer gizli" and g["temperature"] == 0


def test_anthropic_istegi(sunucu):
    adres, alinan, cevaplar = sunucu
    cevaplar["/v1/messages"] = (200, {"content": [{"type": "text", "text": "{\"ozet\": \"y\"}"}]})
    s = AnthropicSaglayici(anahtar="k", adres=adres)
    assert s.uret("s", "i", istem.SEMA) == '{"ozet": "y"}'
    _, basliklar, g = alinan[0]
    assert {a.lower(): v for a, v in basliklar.items()}["x-api-key"] == "k" and "JSON" in g["system"]


def test_http_hatasi_saglayici_hatasina_doner(sunucu):
    adres, _, _ = sunucu
    with pytest.raises(SaglayiciHatasi):
        OllamaSaglayici(adres=adres + "/yok").uret("s", "i", {})


def test_zincir_yedege_gecer(sunucu):
    adres, _, cevaplar = sunucu
    cevaplar["/v1/messages"] = (200, {"content": [{"type": "text", "text": "{}"}]})
    z = ZincirSaglayici([OllamaSaglayici(adres="http://127.0.0.1:9"), AnthropicSaglayici(anahtar="k", adres=adres)])
    assert z.uret("s", "i", {}) == "{}"
    assert z.ad == "anthropic"


def test_ortamdan_kurulum():
    s = ortamdan(ortam={"OLLAMA_HOST": "0.0.0.0:11434", "DT_OZET_MODEL": "qwen3:8b", "DT_OZET_DUSUN": "0"})
    assert isinstance(s, OllamaSaglayici)
    assert (s.adres, s.model, s.dusun) == ("http://localhost:11434", "qwen3:8b", False)
    z = ortamdan(ortam={"DT_OZET_YEDEK": "anthropic", "ANTHROPIC_API_KEY": "k"})
    assert isinstance(z, ZincirSaglayici) and [h.ad for h in z.halkalar] == ["ollama", "anthropic"]


# --- havuz ve hat ---------------------------------------------------------

def test_havuza_kayit_ve_bekleyenler(tmp_path):
    depo = Depo(tmp_path / "db.sqlite")
    a, b = tuzla_karari(), Karar(belediye="istanbul-ibb", kaynak_id="i1", metin=IBB_METNI, tarih="2026-11-12")
    depo.kaydet(a)
    depo.kaydet(b)
    assert set(depo.ozet_bekleyenler()) == {a.id, b.id}
    oz = "Fatih'te Karagümrük Mahallesi'nde 2345 ada 7 parselde bina 5 kattan 8 kata çıktı. Oy çokluğuyla kabul edildi."
    HalkOzetiMotoru(Sahte(yanit(oz, [("Fatih", "Karagümrük")]))).uygula(b)
    depo.kaydet(b)
    assert depo.ozet_bekleyenler() == [a.id]
    # büyükşehir kararı ilçe belediyesinin mahalle sayfasında görünür
    assert [k.kaynak_id for k in depo.mahalle_kararlari("istanbul-fatih", "Karagümrük")] == ["i1"]
    r = depo.db.execute("SELECT durum, model, istem_surumu, ozet FROM halk_ozeti").fetchone()
    assert r == ("tamam", "sahte-1", istem.ISTEM_SURUMU, oz)
    assert depo.getir(b.id).halk_ozeti == oz
    # istem sürümü değişince yeniden yazılacaklar arasına girer
    assert b.id in depo.ozet_bekleyenler(istem_surumu="99")


def test_metin_yok_metin_gelince_yeniden_denenir(tmp_path):
    depo = Depo(tmp_path / "db.sqlite")
    k = Karar(belediye="istanbul-sultangazi", kaynak_id="s1", metin="")
    HalkOzetiMotoru(Sahte()).uygula(k)
    depo.kaydet(k)
    assert depo.ozet_bekleyenler() == []
    k.metin = TUZLA_METNI  # ör. OCR sonrası
    depo.kaydet(k)
    assert depo.ozet_bekleyenler() == [k.id]


def test_eski_sema_guncellenir(tmp_path):
    yol = tmp_path / "db.sqlite"
    db = sqlite3.connect(yol)
    db.executescript("""CREATE TABLE karar (id TEXT PRIMARY KEY, belediye TEXT NOT NULL, kaynak_id TEXT NOT NULL,
        tarih TEXT, karar_no INTEGER, baslik TEXT, konu TEXT, kaynak_url TEXT, metin TEXT, halk_ozeti TEXT,
        veri TEXT NOT NULL, eklendi TEXT, guncellendi TEXT);
        CREATE TABLE karar_mahalle (karar_id TEXT NOT NULL, belediye TEXT NOT NULL, mahalle TEXT NOT NULL,
        PRIMARY KEY (karar_id, mahalle));
        CREATE INDEX mahalle_idx ON karar_mahalle (belediye, mahalle);
        INSERT INTO karar (id, belediye, kaynak_id, veri) VALUES ('a', 'istanbul-tuzla', 'k', '{}');
        INSERT INTO karar_mahalle VALUES ('a', 'istanbul-tuzla', 'Şifa');""")
    db.commit()
    db.close()
    depo = Depo(yol)
    pk = [r[1] for r in depo.db.execute("PRAGMA table_info(karar_mahalle)") if r[5]]
    assert pk == ["karar_id", "belediye", "mahalle"]
    assert depo.db.execute("SELECT * FROM karar_mahalle").fetchall() == [("a", "istanbul-tuzla", "Şifa")]


def test_toplarken_ozet_yazilir(tmp_path, monkeypatch):
    from demokrasitakibi.adapters.base import Adaptor

    class Tek(Adaptor):
        def kararlari_listele(self):
            yield Karar(belediye=self.belediye, kaynak_id="t1", metin=TUZLA_METNI)

    depo = Depo(tmp_path / "db.sqlite")
    motor = HalkOzetiMotoru(Sahte(yanit(IYI_OZET, [("", "Şifa")])))
    s = topla("istanbul-tuzla", depo, adaptor=Tek("istanbul-tuzla", getir=lambda u: None), ozetleyici=motor)
    assert s["yeni"] == 1 and s["ozet_tamam"] == 1
    k = depo.getir(Karar(belediye="istanbul-tuzla", kaynak_id="t1").id)
    # kalıp başvuru sahibinin adresindeki Orhanlı'yı da bulur; model yalnızca Şifa'yı onaylar
    assert k.halk_ozeti == IYI_OZET and k.mahalleler == ["Şifa"]
    assert k.ozet_bilgi["elenen_adaylar"] == ["Orhanlı"]


def test_ozetle_komutu(tmp_path, monkeypatch, capsys):
    db = tmp_path / "db.sqlite"
    depo = Depo(db)
    depo.kaydet(tuzla_karari())
    depo.db.close()
    sahte = Sahte(yanit(IYI_OZET, [("", "Şifa")]))
    monkeypatch.setattr("demokrasitakibi.ozet.ortamdan", lambda *a, **k: sahte)
    assert cli.main(["--veritabani", str(db), "ozetle"]) == 0
    assert "tamam" in capsys.readouterr().out
    assert Depo(db).getir(tuzla_karari().id).halk_ozeti == IYI_OZET
    # ikinci çalıştırmada bekleyen yok, model çağrılmaz
    assert cli.main(["--veritabani", str(db), "ozetle"]) == 0
    assert "bekleyen karar yok" in capsys.readouterr().out
