import json
import sqlite3
from pathlib import Path

import pytest

from demokrasitakibi import topla as t
from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Belge, Karar
from demokrasitakibi.tckn import gecerli, tc_sil, tc_temizle

# Sağlaması tutan, kimseye ait olmayan deneme numaraları
N, M = "10000000146", "11111111110"


@pytest.mark.parametrize("once, sonra", [
    (f"temsilcisi olarak {N} TC Kimlik numaralı Ali VELİ'nin yetkilendirilmesi", "temsilcisi olarak Ali VELİ'nin yetkilendirilmesi"),
    ("olarak *********** TC Kimlik numaralı Ali VELİ'nin", "olarak Ali VELİ'nin"),
    (f"üzere, {N} T.C.Kimlik Numaralı, Mali Hizmetler Müdürü", "üzere, Mali Hizmetler Müdürü"),
    (f"ikamet eden {N} T.C. Kimlik No' lu Ali", "ikamet eden Ali"),
    (f"ikamet eden {N} T.C. Kimlik No? lu Ali", "ikamet eden Ali"),
    ("üyesi 123******** T.C. kimlik no.lu Meclis üyesi Ali", "üyesi Meclis üyesi Ali"),
    ("kızı 123…..456 T.C. kimlik nolu Ayşe", "kızı Ayşe"),
    ("temsilcisinin xxxxxxxxxxx kimlik numaralı Belediye Başkanı", "temsilcisinin Belediye Başkanı"),
    ("oy kullanmaya 12345! T.C.Kimlik Numaralı, Müdür", "oy kullanmaya Müdür"),
    (f"bulunan, T.C. {N} kimlik numaralı Ali VELİ", "bulunan, Ali VELİ"),
    (f"yerine, (T.C. {N}) numaralı Ali VELİ'nin", "yerine, Ali VELİ'nin"),
    ("Belediyemizin T.C. kimlik numaralı Belediye Başkanı", "Belediyemizin Belediye Başkanı"),
    (f"Ali VELİ (T.C. No: {N}), Ayşe CAN (TC:{M}) ve", "Ali VELİ, Ayşe CAN ve"),
    (f"Ali VELİ (TCKN:{N}, 1/5 hisse), Ayşe", "Ali VELİ (1/5 hisse), Ayşe"),
    (f"Ali VELİ (Muhtar/ TC:{N}), Ayşe", "Ali VELİ (Muhtar), Ayşe"),
    (f"Ali VELİ ({N} T.C. Kimlik ) Üsküdar", "Ali VELİ Üsküdar"),
    ("Ali VELİ (Kimlik numarası 123*****456) ve", "Ali VELİ ve"),
    (f"1- Ali VELİ -{N}- Tel 532", "1- Ali VELİ - Tel 532"),
    (f"1. Ali VELİ T.C.: {N} 2. Ayşe CAN T.C.: {M} FATİH", "1. Ali VELİ 2. Ayşe CAN FATİH"),
    (f"Adı- Soyadı T.C. Kimlik No İrtibat Telefon No 1. Ali VELİ {N} 0532-000-00-00", "Adı- Soyadı İrtibat Telefon No 1. Ali VELİ 0532-000-00-00"),
    # üçer üçer ayrılmış numara
    ("Sıra N. Adı- Soyadı T.C. Kimlik No 1. Ali VELİ 100 000 001 46 2. Ayşe CAN", "Sıra N. Adı- Soyadı 1. Ali VELİ 2. Ayşe CAN"),
    ("1. Ali VELİ 100 000 001 46 2. Ayşe CAN", "1. Ali VELİ 2. Ayşe CAN"),
    # OCR'ın bir hanesini bozduğu numara: yalnız kimlik numarası listelenen metinde
    (f"1 Ali VELİ {N} 2 Ayşe CAN 12345678901 3", "1 Ali VELİ 2 Ayşe CAN 3"),
    # dar tablo hücresinde ikiye bölünmüş, sıra numarasının altına ya da bitişiğine yazılmış numara
    ("ADI\nSOYADI\n1\n1000000014\n6\nALİ\nVELİ", "ADI\nSOYADI\n1\n\nALİ\nVELİ"),
    ("KÖYÜ\n100000001\n46\nALİ\nVELİ", "KÖYÜ\n\nALİ\nVELİ"),
    (f"1\n{N}\nALİ\nVELİ", "1\n\nALİ\nVELİ"),
    (f"1-{N} Ali VELİ OSMAN", "1- Ali VELİ OSMAN"),
    ("Ayşe CAN ve Ali VELİ (100 00000146)'nin atanması", "Ayşe CAN ve Ali VELİ'nin atanması"),
    ("Ayşe CAN ve Ali VELİ (100 00000147)'nin atanması", "Ayşe CAN ve Ali VELİ'nin atanması"),
    ("Müdürü Ali VELİ'ye (TC: 10000 000146) bankalarda", "Müdürü Ali VELİ'ye bankalarda"),
    (f"Ali VELİ T.C. No:({N}) tarihli dilekçesi", "Ali VELİ tarihli dilekçesi"),
    # bir hanesi eksik numara: parantezde ya da bilirkişi listesinde
    ("Ali VELİ (1000000014) Ayşe CAN", "Ali VELİ Ayşe CAN"),
    ("bilirkişi listesi\n3\n1000000014\nALİ\nVELİ", "bilirkişi listesi\n3\n\nALİ\nVELİ"),
    # sıra numarasına bitişik, OCR'da sağlaması bozulmuş numara
    ("bilirkişi listesi\n5-10000000147 Ali VELİ", "bilirkişi listesi\n5- Ali VELİ"),
    # listede tek başına, bir hanesi yanlış numara; parantezde etiketli, bir hanesi fazla ya da eksik numara
    ("Bilirkişi listesi 1 AYŞE CAN 2 10000000147 ALİ VELİ 3 CAN", "Bilirkişi listesi 1 AYŞE CAN 2 ALİ VELİ 3 CAN"),
    ("3-Ayşe CAN 4-Ali VELİ (T.C:100000001467) 5-Can", "3-Ayşe CAN 4-Ali VELİ 5-Can"),
    # hesap tablosunun üslü yazıma çevirdiği numara, bilirkişi listesinde
    ("bilirkişi listesi 4 ALİ VELİ 1,00001E+10 5 AYŞE CAN", "bilirkişi listesi 4 ALİ VELİ 5 AYŞE CAN"),
    ("yer alan (Ruhsat No 541, T.C. 1000000014) Lokanta", "yer alan (Ruhsat No 541) Lokanta"),
])
def test_numara_ve_ibaresi_silinir(once, sonra):
    assert tc_sil(once) == sonra
    assert tc_sil(sonra) == sonra


@pytest.mark.parametrize("metin", [
    f"08.03.2021 tarihli ve E.{N} sayılı görüş yazısı",           # sağlaması rastlantıyla tutan evrak sayısı
    f"31.01.2023 tarih ve {N} sayılı yazı",
    f"11255029-310.01-{N} sayılı görüşü",
    "gelir 123 456 789 01 ve 100 000 001 46,50 TL",
    "evrak 12345678901, 100000001467 ve 0532 000 00 00",
    "1234567890 vergi kimlik numaralı ABC Limited Şirketi",
    "190805 yapı kimlik numarası ile “Riskli Yapı”",
    "T.C. KADIKÖY BELEDİYESİ  MECLİS KARARI   No: 12",
    "a) T.C Kimlik Numarası ve Kimlik Bilgileri, b) dilekçe",      # başvuruda istenen belge
    "bütçenin 10.395.271,56 TL olarak ****  kabulü",
])
def test_baska_sayilara_dokunulmaz(metin):
    assert tc_sil(metin) == metin


def test_kimlik_ve_adres_alanlari_kalir():
    r = {"kaynak_id": f"a {N}", "url": f"x {N}", "ham": {"no": N, "not": f"Ali {N} geldi"}}
    assert tc_temizle(r) == {"kaynak_id": f"a {N}", "url": f"x {N}", "ham": {"no": N, "not": "Ali geldi"}}


def _karar(metin):
    return Karar(belediye="istanbul-tuzla", kaynak_id="1", tarih="2024-09-02", karar_no=64, konu=f"{N} TC nolu Ali VELİ",
                 metin=metin, belgeler=[Belge("https://ornek/1.pdf")])


def test_havuza_numara_girmez(tmp_path):
    d = Depo(tmp_path / "h.sqlite")
    d.kaydet(_karar(f"olarak {N} TC Kimlik numaralı Ali VELİ'nin"))
    k = d.getir(_karar("").id)
    assert (k.konu, k.metin) == ("Ali VELİ", "olarak Ali VELİ'nin")
    d.db.close()
    assert N.encode() not in (tmp_path / "h.sqlite").read_bytes()


def test_eski_havuz_bir_kez_temizlenir(tmp_path):
    yol, onbellek = tmp_path / "h.sqlite", tmp_path / "belgeler"
    d = Depo(yol)
    k = _karar("temiz")
    d.kaydet(k)
    kirli = json.dumps({**k.to_dict(), "metin": f"Ali VELİ (T.C. No: {N}) seçildi"}, ensure_ascii=False)
    with d.db:
        d.db.execute("UPDATE karar SET metin = ?, veri = ?", (f"Ali VELİ (T.C. No: {N}) seçildi", kirli))
    belge = t._belge_yolu("https://ornek/1.pdf", onbellek / "istanbul-tuzla")
    belge.parent.mkdir(parents=True)
    belge.write_bytes(b"%PDF")
    assert t.tc_temizligi(d, onbellek) == 1 and not belge.exists()
    assert d.getir(k.id).metin == "Ali VELİ seçildi"
    assert t.tc_temizligi(d, onbellek) == 0
    d.db.close()
    assert N.encode() not in yol.read_bytes()
    assert sqlite3.connect(yol).execute("SELECT metin FROM karar").fetchone() == ("Ali VELİ seçildi",)


def test_tohum_dosyalarinda_kimlik_numarasi_yok():
    """Depo herkese açık: yeni eklenen tohum dosyası numarayla gelirse burada yakalanır."""
    from demokrasitakibi.tohum import _oku

    kirli = {}
    for yol in sorted(Path("tohum").glob("**/*.json*")):
        veri = _oku(yol)
        if tc_temizle(veri) != veri:
            kirli[yol.name] = "python -m demokrasitakibi tohum-temizle"
    assert not kirli
    assert gecerli(N) and not gecerli("12345678901")
