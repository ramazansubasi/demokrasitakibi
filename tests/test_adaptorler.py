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
