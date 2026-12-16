from demokrasitakibi.adapters import ADAPTORLER
from demokrasitakibi.adapters.bayrampasa import BayrampasaAdaptor, belgeler
from demokrasitakibi.kayit import belediyeler
from demokrasitakibi.models import Karar

METIN = """T.C.
BAYRAMPAŞA BELEDİYE BAŞKANLIĞI
MECLİS KARAR ÖZETLERİ
Toplantı Tarihi
05 Ocak 2026
01 NOLU KARAR ÖZETİ:
Yazı İşleri Müdürlüğünün 29.12.2025 tarih ve E.223319 sayılı Meclise havale Başkanlık Onaylı, Başkan Yardımcıları Maaş Ödenekleri ile ilgili teklifi.
KARAR:
Teklifin kabulüne oybirliği ile karar verilmiştir.
02 NOLU KARAR ÖZETİ:
Yazı İşleri Müdürlüğünün, 26.12.2025 tarih ve E.223331 sayılı Meclise havale Başkanlık Onaylı, Huzur Hakkı Tespiti ile ilgili teklifi.
KARAR:
Kabul edilmiştir.
"""


def test_karar_ozetleri_bolunur():
    a = BayrampasaAdaptor("istanbul-bayrampasa")
    k = Karar(belediye="istanbul-bayrampasa", kaynak_id="u.docx", tarih="2026-01-05")
    p = a.bol(k, METIN)
    assert [(x.karar_no, x.baslik, x.tarih) for x in p] == [
        (1, "Başkan Yardımcıları Maaş Ödenekleri", "2026-01-05"),
        (2, "Huzur Hakkı Tespiti", "2026-01-05")]
    assert p[1].kaynak_id == "u.docx#2" and "Kabul edilmiştir" in p[1].metin


def test_yil_sayfalarindan_belgeler():
    ana = {"veri": {"alt_sayfalar": [{"id": 117}, {"id": 299}]}}
    yillar = {117: [{"ad": "04.12.2025", "url": "https://x/is_2.docx"}],
              299: [{"ad": "05.01.2026", "url": "https://x/is_1.docx"}, {"ad": "kapak", "url": "https://x/a.jpg"}]}
    sonuc = belgeler(ana, lambda u: {"veri": {"belgeler": yillar[int(u.rsplit("/", 1)[1])]}})
    assert sonuc == [("2026-01-05", "https://x/is_1.docx"), ("2025-12-04", "https://x/is_2.docx")]


def test_kayit_defterinde_turkiye_kaynagi():
    b = belediyeler()["istanbul-bayrampasa"]
    assert b["erisim"] == "türkiye" and ADAPTORLER[b["adaptor"]] is BayrampasaAdaptor
