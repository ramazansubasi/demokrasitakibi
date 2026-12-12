from demokrasitakibi.models import Karar
from demokrasitakibi.adapters import (BesiktasAdaptor, CatalcaAdaptor, IBBAdaptor, SultangaziAdaptor,
                                       TuzlaAdaptor)


def sahte_tuzla(url):
    sayfa = int(url.rsplit("page=", 1)[1])
    veri = {
        1: [{"id": "a1", "title": "Meclis Kararı 05.03.2025 - 42", "slug": "kurumsal/x/a1",
             "documents": [{"url": "/uploads/a1.pdf", "filename": "a1.pdf"}]}],
        2: [{"id": "a2", "title": "Meclis Kararı", "meetingDate": "2025-04-02T00:00:00",
             "documents": ["https://www.tuzla.bel.tr/uploads/a2.pdf"]}],
    }[sayfa]
    return {"data": veri, "pagination": {"hasMore": sayfa < 2, "total": 2}}


def test_tuzla_sayfalama_ve_alanlar():
    k = list(TuzlaAdaptor("istanbul-tuzla", getir=sahte_tuzla).kararlari_listele())
    assert [x.kaynak_id for x in k] == ["a1", "a2"]
    assert k[0].tarih == "2025-03-05" and k[0].karar_no == 42
    assert k[0].belgeler[0].url == "https://www.tuzla.bel.tr/uploads/a1.pdf"
    assert k[1].tarih == "2025-04-02" and k[1].karar_no is None
    assert k[0].id.startswith("istanbul-tuzla:")


def test_ibb_strapi_sayfalama_ve_metin():
    sayfalar = {
        1: [{"id": 31911, "attributes": {"tarih": "2026-11-12", "kararNo": "1232", "dosyaNo": "1232",
                                         "ozet": "Fatih İlçesi, Karagümrük Mahallesi, 2529 ada",
                                         "detay": "<p>TEKLİF:<br>Karagümrük&nbsp;Mahallesi</p>", "slug": "x"}}],
        2: [{"id": 5, "attributes": {"tarih": "1970-01-01", "kararNo": "", "ozet": "Eski", "detay": ""}}],
    }

    def getir(url):
        sayfa = int(url.split("pagination[page]=")[1].split("&")[0])
        return {"data": sayfalar[sayfa], "meta": {"pagination": {"page": sayfa, "pageCount": 2}}}

    k = list(IBBAdaptor("istanbul-ibb", getir=getir).kararlari_listele())
    assert [x.kaynak_id for x in k] == ["31911", "5"]
    assert (k[0].karar_no, k[0].tarih) == (1232, "2026-11-12")
    assert k[0].metin == "TEKLİF:\nKaragümrük Mahallesi"
    assert k[0].kaynak_url.endswith("/api/meclis-kararlari/31911")
    assert "detay" not in k[0].ham
    assert (k[1].tarih, k[1].karar_no) == (None, None)


def test_ibb_yeniden_eskiye_ve_sahte_tarih():
    istenen = []

    def getir(url):
        istenen.append(url)
        return {"data": [{"id": 103, "attributes": {"tarih": "2000-01-01", "kararNo": "7", "ozet": "x", "detay": ""}}],
                "meta": {"pagination": {"page": 1, "pageCount": 1}}}

    k = list(IBBAdaptor("istanbul-ibb", getir=getir).kararlari_listele())
    assert "sort=id:desc" in istenen[0]
    assert k[0].tarih is None and IBBAdaptor.yeniden_eskiye


def test_besiktas_json_yeniden_eskiye():
    veri = {"data": [
        {"year": 2025, "months": [{"month": 12, "decinions": [{"id": 10, "title": "2025-140", "fileUrl": "https://r2/a.pdf"}]}]},
        {"year": 2026, "months": [
            {"month": 1, "decinions": [{"id": 20, "title": "2026-1", "fileUrl": "https://r2/b.pdf"},
                                       {"id": 21, "title": "2026-2", "fileUrl": "https://r2/c.pdf"}]},
            {"month": 2, "decinions": [{"id": 30, "title": "2026-3", "fileUrl": None}]}]},
    ]}
    k = list(BesiktasAdaptor("istanbul-besiktas", getir=lambda u: veri).kararlari_listele())
    assert [x.kaynak_id for x in k] == ["30", "21", "20", "10"]
    assert k[1].karar_no == 2 and k[1].belgeler[0].url == "https://r2/c.pdf"
    assert k[0].belgeler == [] and k[0].ham["yil"] == 2026


def test_besiktas_pdfsiz_ay_kararlari_bolunur():
    icerik = ('<p><strong>5 Ekim 2009 Meclis Kararları</strong></p><p><strong>2009 / 64 Karar</strong></p>'
              '<p>Belediye Meclisimizin 05 Ekim 2009 tarihli EKİM dönemi toplantısının 1. birleşiminde, '
              'kardeş şehir protokolüne OYBİRLİĞİ ile karar verildi.</p>'
              '<p><strong style="color: red">2009/65 KARAR :</strong></p><p>Akat Mahallesi 1357 ada '
              'plan değişikliğine OYÇOKLUĞU ile karar verildi.</p>')
    veri = {"data": [{"year": 2009, "months": [{"month": 10, "decinions": [
        {"id": 7, "title": None, "fileUrl": None, "content": icerik}]}]}]}
    k = list(BesiktasAdaptor("istanbul-besiktas", getir=lambda u: veri).kararlari_listele())
    assert [x.kaynak_id for x in k] == ["7#2009/65", "7#2009/64"]
    assert [x.karar_no for x in k] == [65, 64]
    # Tarihi yazmayan karar aynı oturumun tarihini alır; oturum başlığı metne katılmaz
    assert [x.tarih for x in k] == ["2009-10-05", "2009-10-05"]
    assert k[1].metin.startswith("Belediye Meclisimizin 05 Ekim 2009") and "Meclis Kararları" not in k[1].metin
    assert k[0].metin.startswith("Akat Mahallesi") and k[0].belgeler == []


def test_besiktas_duz_numara_ve_cift_karar():
    from demokrasitakibi.adapters.besiktas import icerik_bol
    # Kalın başlık yok, numaralar satır başında; aynı karar iki kez yazılmış
    icerik = ('<p>2009/15 Belediye Meclisimiz 04.03.2009 tarihli toplantısında golf kulübü kararı.</p>'
              '<p>2009/16 Belediye Meclisimizin 04 MART 2009 tarihli toplantısında mezarlık kararı.</p>'
              '<p><strong>2009/17 KARAR :</strong></p><p>Balmumcu plan kararı OYBİRLİĞİ ile.</p>'
              '<p><strong>2009/17 KARAR :</strong></p><p>Balmumcu plan kararı OY BİRLİĞİ ile.</p>')
    p = icerik_bol(icerik)
    assert [x["no"] for x in p] == [15, 16, 17]
    assert [x["tarih"] for x in p] == ["2009-03-04"] * 3
    assert p[1]["metin"].startswith("Belediye Meclisimizin 04 MART") and "golf" not in p[1]["metin"]


def test_catalca_tek_sayfa():
    sayfa = '''
    <div class="aski-content-frame" onclick="return openPdfViewer(&quot;/uploads/pdfs/document/meclis-kararlari/a-1.pdf#toolbar=0&quot;, &quot;Kaleiçi Mahallesi plan değişikliği&quot;, event, &quot;classic&quot;)" style="cursor:pointer;">
      <div class="aski-date">
        <span class="material-symbols-rounded"> calendar_today </span>27.11.2026 - 10:33      </div>
      <div class="aski-date-content">Kaleiçi Mahallesi  plan değişikliği</div>
    </div>'''
    k = list(CatalcaAdaptor("istanbul-catalca", getir_metin=lambda u: sayfa).kararlari_listele())
    assert len(k) == 1
    assert k[0].belgeler[0].url == "https://catalca.bel.tr/uploads/pdfs/document/meclis-kararlari/a-1.pdf"
    assert k[0].konu == "Kaleiçi Mahallesi plan değişikliği"
    assert k[0].tarih is None and k[0].ham["yayin_tarihi"] == "2026-11-27"


def test_sultangazi_sayfali_tablo():
    satir = '''<tr><td data-label="Karar No">77</td>
      <td data-label="Tarih">05.11.2026</td>
      <td>Uyg. İmar. Plan Notu Değişikliği</td>
      <td><span class="ecd-type">İmar Planı</span></td>
      <td><a class="ecd-file" href="https://www.sultangazi.bel.tr/uploads/ebys-council-decisions/123.pdf">PDF</a></td></tr>'''
    sayfalar = {1: satir, 2: ""}
    k = list(SultangaziAdaptor("istanbul-sultangazi",
                               getir_metin=lambda u: sayfalar[int(u.rsplit("=", 1)[1])]).kararlari_listele())
    assert [(x.karar_no, x.tarih, x.ham["tur"]) for x in k] == [(77, "2026-11-05", "İmar Planı")]
    assert k[0].belgeler[0].url.endswith("/123.pdf")


def test_buyukcekmece_tablo():
    from demokrasitakibi.adapters import BuyukcekmeceAdaptor
    sayfa = '''<table><tbody>
      <tr><td><p>04 Kas&#x131;m, 2026</p><h5>BAH&#xC7;E D&#xDC;ZENLEME PROJELER&#x130;-04.11.2026-(112)</h5></td>
          <td><a href="/upload/files/bahce-112.pdf" target="_blank">İndir</a></td></tr>
      <tr><td><p>06 Ocak, 2009</p><h5>ENC&#xDC;MEN &#xDC;YES&#x130; SE&#xC7;&#x130;M&#x130;-(3)</h5></td>
          <td><a href="/upload/files/encumen-3.pdf">İndir</a></td></tr>
      <tr><td>başlık satırı</td></tr>
    </tbody></table>'''
    k = list(BuyukcekmeceAdaptor("istanbul-buyukcekmece", getir_metin=lambda u: sayfa).kararlari_listele())
    assert [(x.karar_no, x.tarih, x.ham["yayin_tarihi"]) for x in k] == [
        (112, "2026-11-04", "2026-11-04"), (3, None, "2009-01-06")]
    assert k[0].konu == "BAHÇE DÜZENLEME PROJELERİ-04.11.2026-(112)"
    assert k[0].belgeler[0].url == "https://www.bcekmece.bel.tr/upload/files/bahce-112.pdf"


def test_buyukcekmece_tarih_pdf_kutusundan():
    """Satırdaki tarih (ör. "03 Ekim, 2002") karar tarihi değildir; PDF'in başlık kutusu esas alınır."""
    from demokrasitakibi.adapters import BuyukcekmeceAdaptor
    from demokrasitakibi.adapters.buyukcekmece import baslik_tarihi
    a = BuyukcekmeceAdaptor("istanbul-buyukcekmece", getir_metin=lambda u: "")
    kutu = ("T.C. BÜYÜKÇEKMECE BELEDİYE BAŞKANLIĞI MECLİS KARARI Karar Tarihi Karar No Kararın- "
            "Türkiye Belediyeler Birliğine Üye Seçimi; 07 / 04 /2009 ( 20 ) Konusu BAŞKAN : ...")
    k = Karar(belediye="istanbul-buyukcekmece", kaynak_id="u1", baslik="TÜRKİYE BELEDİYELER BİRLİĞİNE ÜYE SEÇİMİ-20",
              ham={"yayin_tarihi": "2002-10-03"})
    [k] = a.bol(k, kutu)
    assert (k.tarih, k.karar_no) == ("2009-04-07", 20)
    # Başlıkta yanlış yıl: kutu kazanır
    k = Karar(belediye="istanbul-buyukcekmece", kaynak_id="u2", baslik="SOKAK İSMİ-10.01.2018-(20)", tarih="2018-01-10")
    [k] = a.bol(k, kutu)
    assert k.tarih == "2009-04-07"
    # Kutudaki numara başlıktakiyle uyuşmuyor: PDF başka karara ait, başlık tarihi kalır
    k = Karar(belediye="istanbul-buyukcekmece", kaynak_id="u3", baslik="ARSA SATIŞI-09.12.2016-(118)", tarih="2016-12-09")
    [k] = a.bol(k, kutu)
    assert (k.tarih, k.karar_no) == ("2016-12-09", 118)
    # Başlıkta iki tarih: ilki anılan planın onay tarihi
    assert baslik_tarihi("17.06.2004 ONAYLI-B.ÇEKMECE İMAR PLAN NOTU TADİLATI-06.04.2016-60") == "2016-04-06"


def test_eslestir_tarihleri_duzeltir(tmp_path, monkeypatch):
    from demokrasitakibi.depo import Depo
    from demokrasitakibi.topla import eslestir
    d = Depo(tmp_path / "k.sqlite")
    metin = "Karar Tarihi Karar No Kararın- İmar Plan Notu İlavesi; 05 / 03 /2010 ( 16 ) Konusu"
    d.kaydet(Karar(belediye="istanbul-buyukcekmece", kaynak_id="a", baslik="İMAR PLAN NOTU İLAVESİ-(16)",
                   tarih="2004-06-17", karar_no=16, metin=metin))
    # data/tarih_duzeltme.json: kaynağın kendi belgesindeki yazım hatası
    sile = Karar(belediye="istanbul-sile", kaynak_id="x", tarih="2021-04-09")
    d.kaydet(sile)
    monkeypatch.setattr("demokrasitakibi.topla.tarih_duzeltmeleri", lambda: {sile.id: "2024-04-09"})
    assert eslestir(d, zorla=True) == 2
    k = d.getir(Karar(belediye="istanbul-buyukcekmece", kaynak_id="a").id)
    assert k.tarih == "2010-03-05"
    assert d.db.execute("SELECT tarih FROM karar WHERE id = ?", (k.id,)).fetchone()[0] == "2010-03-05"
    assert d.getir(sile.id).tarih == "2024-04-09"


def test_tarih_duzeltme_dosyasi():
    from demokrasitakibi.kayit import belediyeler, tarih_duzeltmeleri
    for kid, tarih in tarih_duzeltmeleri().items():
        assert kid.split(":")[0] in belediyeler() and len(tarih) == 10


def test_kagithane_yil_sayfalari():
    from demokrasitakibi.adapters import KagithaneAdaptor
    menu = ('<a href="/kagithane_belediyesi/meclis-2026/2026-Meclis-Kararlari/672/0/0">2026</a>'
            '<a href="https://www.kagithane.istanbul/kagithane_belediyesi/meclis/2019-Meclis-Kararlari/196/0/0">2019</a>')
    kart = '''<div class="item"><a class="zoom" href="/images/meclisler/Meclis-kararlari/{y}/Meclis-karari-{n}.{u}">
      <div class="Mec-En"><span>TARİH </span>{t}</div>
      <div class="Mec-En"><span>KARAR NO </span>{n}</div>
      <div class="Mec-En"><span>KARAR ÖZET </span>{o}</div></a></div>'''
    sayfalar = {
        "672": menu + kart.format(y=2026, n=89, u="pdf", t="08 Ekim 2026", o="Mali Yılı Bütçesi"),
        "196": menu + kart.format(y=2019, n=2, u="jpg", t="07 Ocak 2019", o="Denetim Komisyonu"),
    }
    k = list(KagithaneAdaptor("istanbul-kagithane",
                              getir_metin=lambda u: sayfalar[u.split("/")[-3]]).kararlari_listele())
    assert [(x.ham["yil"], x.karar_no, x.tarih, x.konu) for x in k] == [
        (2026, 89, "2026-10-08", "Mali Yılı Bütçesi"), (2019, 2, "2019-01-07", "Denetim Komisyonu")]
    assert k[1].belgeler[0].url.endswith("/2019/Meclis-karari-2.jpg")


def test_esenyurt_form():
    from demokrasitakibi.adapters import EsenyurtAdaptor

    class Sahte(EsenyurtAdaptor):
        def _oturum_ac(self):
            return ('<input name="__RequestVerificationToken" type="hidden" value="T1" />'
                    '<select id="meclisYil" name="Yil"><option value="">Seçiniz</option>'
                    '<option value="2026">2026</option></select>')

        def _post(self, yol, veri):
            assert self._token == "T1"
            if "Donemler" in yol:
                return '[{"Id":21,"Value":"2026 Meclis"}]'
            assert veri["Donem"] == "21" and veri["Yil"] == "2026"
            return '''<table id="detayTablosu"><tr><th>KararNo</th></tr>
              <tr> <td> 139 </td> <td> 03.11.2026 </td> <td> Şartlı Bağış </td>
                   <td> <div><span>Hibe kapsamında&nbsp;bağışların kabulü.</span></div> </td> </tr></table>'''

    k = list(Sahte("istanbul-esenyurt").kararlari_listele())
    assert [(x.karar_no, x.tarih, x.konu, x.metin) for x in k] == [
        (139, "2026-11-03", "Şartlı Bağış", "Hibe kapsamında bağışların kabulü.")]
    assert k[0].kaynak_id == "2026/21/139" and k[0].belgeler == []


def test_tarih_virgullu_ay_adi():
    from demokrasitakibi.metin import tarih_cevir
    assert tarih_cevir("04 Kasım, 2026") == "2026-11-04"


def test_goruntu_belgesi_ocr_yolu(monkeypatch):
    from demokrasitakibi import metin
    monkeypatch.setattr(metin, "goruntu_ocr", lambda b, **kw: "OCR:" + str(len(b)))
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 10
    assert metin.pdf_metni(jpeg, ocr=True) == "OCR:14"
    assert metin.pdf_metni(jpeg, ocr=False) == ""


def test_ara_sertifika_yuklenir():
    from demokrasitakibi.http import ssl_baglami
    konular = [dict(x[0] for x in c["subject"]).get("commonName") for c in ssl_baglami().get_ca_certs()]
    assert "Sectigo Public Server Authentication CA DV R36" in konular
