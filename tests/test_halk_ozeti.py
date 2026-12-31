"""Halk Özeti motoru testleri. Gerçek bir model gerekmez: sağlayıcılar sahte."""
import json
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
    assert k.ilce_mahalleler == {"istanbul-fatih": ["Karagümrük"]} and k.mahalleler == ["Karagümrük"]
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


def test_kisaltmalar_cumleyi_bolmez():
    for o in ("Protokolü Başkan A. Mehmet Eriş imzalayacak.", "Erzene'de Ord. Prof. Dr. Ekrem Akurgal Parkı yapılacak.",
              "Arsa Sepiciler Deri San. Tic. A.Ş. adına onaylandı.", "Arsa Asran Müh. Ltd. Şti. şirketine verildi."):
        assert denetim.cumleler(o) == [o] and denetim.kisalt(o) == o
    assert len(denetim.cumleler("Park için 5 KM. yol açılacak. Yol 2027'de bitecek.")) == 2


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


def test_ozetle_sure_dolunca_durur(tmp_path, monkeypatch, capsys):
    db = tmp_path / "db.sqlite"
    depo = Depo(db)
    depo.kaydet(tuzla_karari())
    depo.db.close()
    sahte = Sahte(yanit(IYI_OZET, [("", "Şifa")]))
    monkeypatch.setattr("demokrasitakibi.ozet.ortamdan", lambda *a, **k: sahte)
    assert cli.main(["--veritabani", str(db), "ozetle", "--sure", "0"]) == 0
    assert "bekleyen karar yok" in capsys.readouterr().out
    assert Depo(db).getir(tuzla_karari().id).halk_ozeti == ""


def test_ozet_bekleyenler_yil_suzgeci(tmp_path):
    depo = Depo(tmp_path / "db.sqlite")
    for i, t in enumerate(["2026-03-01", "2025-12-30", "2026-11-02"]):
        depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id=f"y{i}", tarih=t, metin="x"))
    ids = depo.ozet_bekleyenler(["istanbul-tuzla"], yillar=[2026])
    assert [depo.getir(i).tarih for i in ids] == ["2026-11-02", "2026-03-01"]


def test_dolgu_cumlesi_bulunur_ve_atilir():
    from demokrasitakibi.ozet import denetim
    oz = ("Cami Mahallesi'ndeki Ova Sokak'taki park \"Drama Parkı\" adını aldı. "
          "Bu karar, mahalle sakinlerinin parkı kullanabilmesi için alınmıştır.")
    assert denetim.dolgu_cumleleri(oz) == ["Bu karar, mahalle sakinlerinin parkı kullanabilmesi için alınmıştır."]
    assert denetim.dolguyu_at(oz) == "Cami Mahallesi'ndeki Ova Sokak'taki park \"Drama Parkı\" adını aldı."
    # Somut bilgi taşıyan cümle dolgu sayılmaz; tek cümle kalmazsa özet korunur
    assert denetim.dolgu_cumleleri("Gül Sokağı'na 2.400 m²'lik Şifa Parkı yapılacak.") == []
    tek = "Bu düzenleme yaşam kalitesine katkı sağlayacak."
    assert denetim.dolguyu_at(tek) == tek


def test_mevzuat_atfi_bulunur():
    from demokrasitakibi.ozet import denetim
    assert denetim.mevzuat_atiflari("5393 Sayılı Belediye Kanunu'nun 18. maddesi kapsamında kabul edildi.")
    assert denetim.mevzuat_atiflari("Cami Mahallesi'nde Ova Sokak'taki parkın adı Drama Parkı oldu.") == []


def test_metinde_olmayan_ad_ve_kisaltma():
    from demokrasitakibi.ozet import denetim
    kaynak = "TUZLA BELEDİYE BAŞKANLIĞI ... Cami Mahallesi Ova Sokak üzerindeki parkın \"Drama Parkı\" olarak isimlendirilmesi"
    assert denetim.metinde_olmayan_adlar("Cami Mahallesi'ndeki Ova Sokak'taki Şifa Parkı \"Drama Parkı\" oldu.", kaynak) == ["Şifa"]
    assert denetim.metinde_olmayan_adlar("Tuzla Belediyesi, Cami Mahallesi'nde parkın adını \"Drama Parkı\" yaptı.", kaynak) == []
    uzun = "Birinci cümle. İkinci cümle. Üçüncü cümle."
    assert denetim.kisalt(uzun) == "Birinci cümle. İkinci cümle."


def test_ici_bos_sonuc_ve_aciklama_cumlesi():
    from demokrasitakibi.ozet import denetim
    assert denetim.bos_sonuc("2026 yılında belediye hizmetlerinde uygulanacak ücretler kabul edildi.")
    assert not denetim.bos_sonuc("Emekliler çayı 3 TL'ye içecek; ücret tarifesi kabul edildi.")
    assert denetim.dolgu_cumleleri("Komisyona üç kişi seçildi. Kararda hiçbir yer adı geçmiyor.") == ["Kararda hiçbir yer adı geçmiyor."]


def test_resmi_olmayan_mahalle():
    from demokrasitakibi.ozet import denetim
    tuzla = ["Aydınlı", "Postane", "Şifa", "Evliya Çelebi"]
    assert denetim.resmi_olmayan_mahalleler("Merkez Mahallesi'ndeki 8206 parsel spor alanı oldu.", tuzla) == ["Merkez"]
    assert denetim.resmi_olmayan_mahalleler("Postane Mahallesi ve Evliya Çelebi Mahallesi'nde park yapıldı.", tuzla) == []


# --- kişi adları -------------------------------------------------------------

SECIM_METNI = (
    "T.C. TUZLA BELEDİYE BAŞKANLIĞI Meclis Kararı KARAR TARİHİ 05.11.2026 KARAR NO 147 KARAR KONUSU "
    "“Çevre, Sağlık ve Ulaşım Komisyonu Üye Seçimi” BELEDİYE MECLİSİNİ TEŞKİL EDEN ÜYELER Belediye Meclisi, "
    "Belediye Başkanı Av. Eren Ali BİNGÖL’ün Başkanlığında; Üyelerden, Gökhan CAN, Özcan TÜRK, Ali Ekber KIZILKAN "
    "ve Adem UÇAR’ın iştiraki ile toplandı. TEKLİF VE KARAR : Meclis Üyesi Hasan ÖZDEMİR hakkındaki tedbir "
    "uzatıldı. K A R A R : Yapılan Açık Oylama Neticesinde; Çevre, Sağlık ve Ulaşım Komisyonu Üyeliklerine; "
    "1- İbrahim Nazmi İŞ, 2- Mustafa GEDİKOĞLU, 3- Erdal Yasin TÜYSÜZ’ün seçilmeleri, 2’nci birleşimi, 1’inci "
    "oturumunda oy birliğiyle kararlaştırılmıştır. Av. Eren Ali BİNGÖL Abdurrahman İSENÇ Arzu YELKEN "
    "Belediye ve Meclis Başkanı Divan Kâtibi Divan Kâtibi"
)
RAPORLU_METIN = (
    "Ahmet YILMAZ’ın iştiraki ile toplandı. TEKLİF : Şehit Rasim KALAY ve Gülendam ŞEN isimlerinin Aydınlı'da "
    "isimsiz yollara verilmesi. HUKUK, TARİFELER VE İSİMLENDİRME KOMİSYONU RAPORU: Türel AĞYOL (Kom.Bşk.), "
    "Volkan BEŞİROĞLU (Rpr.), Hakan TUNÇTÜRK (Üye), K A R A R : komisyon raporunun kabulüne oybirliğiyle "
    "kararlaştırılmıştır. Ülkü SAKALAR Meclis 1’inci Başkan V."
)


def test_kisi_adlari_katilimci_ve_imzalar_haric():
    adlar = denetim.kisi_adlari(SECIM_METNI)
    assert adlar == ["Hasan Özdemir", "İbrahim Nazmi İş", "Mustafa Gedikoğlu", "Erdal Yasin Tüysüz"]
    # komisyon raporu imzaları ve kararın altındaki imza bloğu sayılmaz
    assert denetim.kisi_adlari(RAPORLU_METIN) == ["Rasim Kalay", "Gülendam Şen"]
    # yalnızca kurum, yer ve kısaltma içeren metinde kişi yok
    assert denetim.kisi_adlari("Tepeören Mahallesi 441 Ada 1 Parsel TOKİ hissesi. KARAR : kabul edildi.") == []
    assert denetim.kisi_adlari("Belediye Başkanımız Sayın Av. Eren Ali BİNGÖL'e yetki verilmesi. "
                               "oybirliğiyle kararlaştırılmıştır.") == ["Eren Ali Bingöl"]


def test_kisi_adlari_raporu_hazirlayan_haric():
    metin = ("ÖZÜ: SİPAŞ Genel Kurul Toplantısı. TALEP: Bu konuda Yazı İşleri Müdür Vk. Erker EKER’in hazırladığı "
             "rapor okundu. RAPOR: genel kurulda Belediye Başkan Vekili Sayın Sacit TERZİ’ye temsil yetkisi verilmesi. "
             "KARAR: Yapılan görüşmeler sonuncunda Oy birliğiyle karar verildi.")
    assert denetim.kisi_adlari(metin) == ["Sacit Terzi"]


def test_sayili_mahalle_adi_resmi_sayilir():
    bilinen = ["Gazi", "50. Yıl", "75. Yıl"]
    assert denetim.resmi_olmayan_mahalleler("50.Yıl Mahallesi'nde park yapılacak.", bilinen) == []
    assert denetim.resmi_olmayan_mahalleler("50. Yıl Mahallesi ve Merkez Mahallesi", bilinen) == ["Merkez"]


def test_kisi_adlari_kararda_hazir_bulunanlar_haric():
    metin = ("Mustafa DEMİR tarafından sözlü bir öneri getirildi. Teklif- Karar olarak Oy Birliği ile kabul edildi. "
             "KARARDA HAZIR BULUNANLAR: (Yoklama Listesi) ALİ YURT, Av. Hacı ORHAN Erdal UÇAR Serdar AYDUĞAN "
             "Meclis 1. Başkan Vekili Meclis Kâtibi Meclis Kâtibi Cahit ALTUNAY Belediye Başkanı")
    assert denetim.kisi_adlari(metin) == ["Mustafa Demir"]


def test_kisi_adlari_ankara_izmir_imzalari_haric():
    """Kararın altındaki imzalar kararın konusu değildir; önergeyi veren ve yetki verilen kişi konusudur."""
    abb = ("Meclis Üyesi Ayşe ÖRNEK tarafından verilen önerge üzerine Çevre Komisyonu Raporu oylanarak oybirliği ile "
           "kabul edildi. Ali DENEME Meclis 1. Başkan V. Veli MİSAL Divan Katibi Can TASLAK Divan Katibi "
           "T.C. ANKARA BÜYÜKŞEHİR BELEDİYE MECLİSİ Raporumuz Büyükşehir Belediye Meclisinin onayına arz olunur. "
           "Naz BİRİNCİ Komisyon Başkanı Ece İKİNCİ Başkan Vekili Efe ÜÇÜNCÜ Üye Su DÖRDÜNCÜ Üye")
    assert denetim.kisi_adlari(abb) == ["Ayşe Örnek"]
    kazan = ("raporu komisyondan geldiği şekliyle oylanarak oy birliği ile kabul edildi. "
             "Ali DENEME Veli MİSAL Can TASLAK Meclis Başkanı Kâtip Üye Kâtip Üye")
    assert denetim.kisi_adlari(kazan) == []
    etimesgut = ("Meclis Üyesi Sayın Ayşe ÖRNEK ve arkadaşlarının önergesi okundu. Meclis Başkanı Sayın Ali DENEME’ in "
                 "sözlü önergesi gereği konunun komisyona havalesine oybirliği ile karar verildi.")
    assert denetim.kisi_adlari(etimesgut) == ["Ayşe Örnek"]
    elmadag = ("KARAR KONUSU : yetki verilmesi. MEC.BAŞK. : Ali DENEME ÜYE.....: Veli MİSAL ÜYE.....: Can TASLAK "
               "Belediye Meclisi 5393 sayılı kanunun 20. maddesi gereğince toplandı. GÜNDEM : 16 K A R A R "
               "Belediye Başkanı Ayşe ÖRNEK’e yetki verilmesine karar verildi.")
    assert denetim.kisi_adlari(elmadag) == ["Ayşe Örnek"]
    # virgülle sayılan seçilmiş üyeler imza sanılmaz
    secim = "Komisyon üyeliklerine Meclis üyesi Ali DENEME, Veli MİSAL, Can TASLAK'ın seçilmelerine karar verildi."
    assert denetim.kisi_adlari(secim) == ["Ali Deneme", "Veli Misal", "Can Taslak"]


def test_kisi_adlari_oy_listesi_ve_soz_alanlar_haric():
    oylar = ("Oylama sonucunda 7 RED (Üyeler Ali BİRLİK, Veli İKİZ, Can ÜÇER, Ece DÖRTLER, Efe BEŞİR, Su ALTAN, "
             "Naz YEDİEL, Cem SEKİZOĞLU, Ada DOKUZLU, Ege ONAR) oyla Ayşe ÖRNEK'in önergesinin reddine karar verildi.")
    assert denetim.kisi_adlari(oylar) == ["Ayşe Örnek"]
    soz = "A Partisi Grubu adına Ali DENEME, B Partisi Grubu adına Veli MİSAL söz aldı. Kabulüne karar verildi."
    assert denetim.kisi_adlari(soz) == []


def test_cumleler_sira_sayisindan_bolunmez():
    ozet = "Pursaklar 2. Etap 3. Bölge'de plan değişikliği kabul edildi. Yeşil alan 1.200 m² arttı."
    assert denetim.cumleler(ozet) == ["Pursaklar 2. Etap 3. Bölge'de plan değişikliği kabul edildi.",
                                      "Yeşil alan 1.200 m² arttı."]
    assert denetim.kisalt(ozet) == ozet


def test_eksik_kisi_adlari():
    tam = ("Çevre, Sağlık ve Ulaşım Komisyonu'na İbrahim Nazmi İş, Mustafa Gedikoğlu ve Erdal Yasin Tüysüz seçildi; "
           "Hasan Özdemir'in görevden uzaklaştırılması uzatıldı.")
    assert denetim.eksik_kisi_adlari(tam, SECIM_METNI) == []
    # ilk ad + soyad yeterli
    assert denetim.eksik_kisi_adlari(tam.replace("İbrahim Nazmi İş", "İbrahim İş"), SECIM_METNI) == []
    assert denetim.eksik_kisi_adlari("Çevre Komisyonu'na 3 meclis üyesi seçildi.", SECIM_METNI) == [
        "Hasan Özdemir", "İbrahim Nazmi İş", "Mustafa Gedikoğlu", "Erdal Yasin Tüysüz"]
    # adlar karakter sınırına sayılmaz
    assert denetim.ozet_siniri(SECIM_METNI) > denetim.EN_UZUN_OZET


def test_kisi_adi_yoksa_yeniden_istenir():
    k = Karar(belediye="istanbul-tuzla", kaynak_id="t147", tarih="2026-11-05", karar_no=147, metin=SECIM_METNI)
    eksik = "Çevre, Sağlık ve Ulaşım Komisyonu'na 3 meclis üyesi seçildi."
    tam = ("Çevre, Sağlık ve Ulaşım Komisyonu'na İbrahim Nazmi İş, Mustafa Gedikoğlu ve Erdal Yasin Tüysüz seçildi; "
           "Hasan Özdemir'in görevden uzaklaştırılması uzatıldı.")
    s = Sahte(yanit(eksik), yanit(tam))
    sonuc = HalkOzetiMotoru(s).uygula(k)
    assert "adı geçen kişiler özette yok" in s.istemler[1] and "Mustafa Gedikoğlu" in s.istemler[1]
    assert sonuc.durum == "tamam" and k.halk_ozeti == tam


def test_kisaltma_kisi_adlarini_dusurmez():
    k = Karar(belediye="istanbul-tuzla", kaynak_id="t147", tarih="2026-11-05", karar_no=147, metin=SECIM_METNI)
    uc_cumle = ("Çevre, Sağlık ve Ulaşım Komisyonu'na üye seçildi. Seçim oybirliğiyle yapıldı. "
                "Seçilenler İbrahim Nazmi İş, Mustafa Gedikoğlu, Erdal Yasin Tüysüz ve Hasan Özdemir.")
    sonuc = HalkOzetiMotoru(Sahte(yanit(uc_cumle), yanit(uc_cumle))).ozetle(k)
    assert "Mustafa Gedikoğlu" in sonuc.ozet
    assert "kişi adları düşmesin diye özet kısaltılmadı" in sonuc.uyarilar


def test_istem_kisi_adi_kurali():
    assert "KİŞİ ADLARI" in istem.SISTEM
    from demokrasitakibi.ozet import api
    assert "adlarını yazma" not in api.EK_KURALLAR
    # API örnekleri de güncel kurallara uyar: kısa, oybirliği yok
    for _, ozet, _ in api.ORNEKLER:
        assert len(denetim.cumleler(ozet)) <= 2 and "oybirliğiyle" not in ozet


def test_istem_tbmm_belediye_meclisi_ayrimi():
    assert "HANGİ MECLİS" in istem.SISTEM and 'her zaman "TBMM" yaz' in istem.SISTEM


def test_istem_karar_aniyla_yazilir():
    assert "KARAR ANIYLA YAZ" in istem.SISTEM


# --- gerçek Tuzla kararlarında katılımcı / kararda adı geçen ayrımı -----------

def _tuzla_tohumu():
    import gzip
    from pathlib import Path
    yol = Path(__file__).resolve().parent.parent / "tohum" / "istanbul-tuzla.json.gz"
    with gzip.open(yol, "rt", encoding="utf-8") as f:
        return {(k["tarih"], str(k["karar_no"])): k for k in json.load(f)}


def _katilimcilar(metin):
    """Kararın başındaki "... iştiraki ile toplandı" listesindeki soyadları."""
    import re
    bas = re.search(r"(?is)(?:iştirak|katılım)\w*\s+ile\s+toplandı", metin)
    return re.findall(r"[A-ZÇĞİÖŞÜ][a-zçğıöşü]+ ([A-ZÇĞİÖŞÜ]{2,})", metin[:bas.end()])


def test_gercek_kararlar_katilimcilar_kararda_adi_gecenlerle_karismaz():
    kararlar = _tuzla_tohumu()
    # 2026/147: 34 üye toplantıya katıldı; yalnızca komisyona seçilen 5 üye ve tedbiri uzatılan üye kararda geçiyor
    k = kararlar[("2026-11-05", "147")]
    assert len(_katilimcilar(k["metin"])) >= 30
    assert denetim.kisi_adlari(k["metin"]) == ["Hasan Özdemir", "İbrahim Nazmi İş", "Mustafa Gedikoğlu",
                                               "Erdal Yasin Tüysüz", "Ekin Gökmen", "Musa Avyüzen"]
    # 2026/153: başkan hem toplantının başkanı hem imzacı; kararda yetki verilen kişi olarak geçtiği için yazılır,
    # katılımcı listesindeki 34 üyenin hiçbiri yazılmaz
    assert denetim.kisi_adlari(kararlar[("2026-11-05", "153")]["metin"]) == ["Eren Ali Bingöl"]
    # 2025/24: genel kurula seçilen iki üye ve yetki verilen başkan
    assert denetim.kisi_adlari(kararlar[("2025-02-03", "24")]["metin"]) == [
        "Eren Ali Bingöl", "Filiz Akyol Akar", "Gökhan Can"]
    # 2025/38: teklifi veren üye
    assert denetim.kisi_adlari(kararlar[("2025-02-06", "38")]["metin"]) == ["Eyüp Sunar"]
    # 2011 biçimi: "teşkil eden zevat Meclis 1'nci Başkan Vekili Muzaffer AYTEMUR'un Başkanlığında; Üyelerden,
    # A.ÇABUK - Fuat KİNSİZ ..." listesi ve oturum başkanı alınmaz; kararda teklif veren komisyon başkanı alınır
    assert denetim.kisi_adlari(kararlar[("2011-05-06", "62")]["metin"]) == ["Serhan Kural"]
    assert denetim.kisi_adlari(kararlar[("2011-06-10", "68")]["metin"]) == []
    # yönetim kuruluna görevlendirilen başkan ve yedek üye ("Dr.Şadi YAZICI" bitişik yazımı dahil)
    assert denetim.kisi_adlari(kararlar[("2011-05-04", "58")]["metin"]) == ["Şadi Yazıcı", "Ahmet Çabuk"]
    # kararda kimse adıyla geçmiyorsa katılımcılar, komisyon raporu imzaları ve imza bloğu hiç alınmaz
    for anahtar in [("2025-01-09", "12"), ("2023-12-07", "143"), ("2023-09-07", "99")]:
        assert denetim.kisi_adlari(kararlar[anahtar]["metin"]) == []


def test_gercek_kararlarda_her_ad_kararin_govdesinde_gecer():
    """Bulunan her kişi, katılımcı listesi ve imzalar atıldıktan sonra kalan metinde adıyla geçmeli."""
    import re

    def buyuk(s):
        return s.replace("i", "İ").replace("ı", "I").upper()

    sayi = 0
    for k in _tuzla_tohumu().values():
        govde = denetim._kisi_bolumu(k.get("metin") or "")
        for ad in denetim.kisi_adlari(k.get("metin") or ""):
            p = ad.split()
            assert ad in govde or re.search(re.escape(p[0]) + r"\s+(?:\S+\s+){0,2}" + re.escape(buyuk(p[-1])), govde), \
                (k["karar_no"], ad)
            sayi += 1
    assert sayi > 300


def test_istem_kararda_adi_gecenleri_listeler():
    k = Karar(belediye="istanbul-tuzla", kaynak_id="t147", karar_no=147, metin=SECIM_METNI)
    iste = istem.kullanici_istemi(k, SECIM_METNI, "Tuzla Belediyesi", [], [])
    satir = next(x for x in iste.splitlines() if x.startswith("Kararda adı geçen kişiler"))
    assert "Mustafa Gedikoğlu" in satir and "Hasan Özdemir" in satir
    # toplantıya katılan ama kararda geçmeyen üyeler ve imzacılar listede yok
    for ad in ("Gökhan Can", "Özcan Türk", "Adem Uçar", "Abdurrahman İsenç", "Arzu Yelken", "Eren Ali Bingöl"):
        assert ad not in satir
