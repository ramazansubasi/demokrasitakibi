from demokrasitakibi.adapters import TuzlaAdaptor, IBBAdaptor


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
