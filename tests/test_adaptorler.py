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


def test_ibb_farkli_alan_adlari():
    def getir(url):
        if url.endswith("page=1&pageSize=100"):
            return {"data": [{"id": 3609, "kararNo": "880", "kararTarihi": "13.10.2021",
                              "konu": "Orhanlı Bölgesi UİP Değişikliği", "pdfUrl": "/files/880.pdf"}]}
        return {"data": []}

    k = list(IBBAdaptor("istanbul-ibb", getir=getir).kararlari_listele())
    assert len(k) == 1
    assert (k[0].karar_no, k[0].tarih) == (880, "2021-10-13")
    assert k[0].belgeler[0].url == "https://www.ibb.istanbul/files/880.pdf"
