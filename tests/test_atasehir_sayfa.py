from demokrasitakibi.adapters.atasehir import AtasehirAdaptor, sayfa_metni
from demokrasitakibi.models import Karar

SAYFA = """<html><body><div class="desc" id="icerikTxt">
<p><strong>14.11.2023 tarihli ve 2023/092 sayılı karar:</strong>  Ata&scaron;ehir Plan ve Proje
M&uuml;d&uuml;rl&uuml;ğ&uuml;n&uuml;n teklifi okunarak OYBİRLİĞİ ile karar verildi.</p>
<p> </p><br /></div><!-- DÖKÜMAN --></body></html>"""


def test_sayfa_metni():
    m = sayfa_metni(SAYFA)
    assert m.startswith("14.11.2023 tarihli ve 2023/092 sayılı karar:")
    assert "Müdürlüğünün teklifi" in m.replace("\n", " ")
    assert sayfa_metni("<html>yok</html>") == ""


def test_pdfsiz_karar_sayfadan_okunur():
    a = AtasehirAdaptor.__new__(AtasehirAdaptor)
    a.ayarlar = {}
    a.belediye = "istanbul-atasehir"
    a.getir_metin = lambda url: SAYFA
    k = Karar(belediye="istanbul-atasehir", kaynak_id="u", kaynak_url="u")
    [k] = a.bol(k, "")
    assert "OYBİRLİĞİ ile karar verildi" in k.metin
    assert k.belgeler == []
