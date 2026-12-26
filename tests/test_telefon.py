"""Kişilerin cep telefonu silinir; sabit hatlar, kurum hatları ve başka sayılar kalır."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Karar
from demokrasitakibi.telefon import telefon_sil


@pytest.mark.parametrize("once, sonra", [
    ("Adı- Soyadı İrtibat Telefon No 1. Ali VELİ 0532-000-00-00 2. Ayşe CAN 0533-000-00-00 KARAR :",
     "Adı- Soyadı 1. Ali VELİ 2. Ayşe CAN KARAR :"),
    ("ADI SOYADI TELEFON NO 1. Ali VELİ 0 532 000 00 00 2. Ayşe CAN 0 533 000 00 00", "ADI SOYADI 1. Ali VELİ 2. Ayşe CAN"),
    ("1- Ali VELİ - Tel 532 000 00 00 2- Ayşe CAN - Tel 533 000 00 00 Görevlendirilmesi",
     "1- Ali VELİ 2- Ayşe CAN Görevlendirilmesi"),
    ("Sok.No:7/5 0532 000 00 00 YEDEK Ali", "Sok.No:7/5 YEDEK Ali"),
    ("Ali VELİ 0532 0000000 Cebeci mah.", "Ali VELİ Cebeci mah."),
    ("Ali VELİ 05320000000", "Ali VELİ"),
    ("Ali VELİ (0532 000 00 00), Ayşe", "Ali VELİ, Ayşe"),
    ("Ali VELİ +90 532 000 00 00, Ayşe", "Ali VELİ, Ayşe"),
    ("Dâhili:30073 Gsm : 05320000000 Kep : a@b", "Dâhili:30073 Kep : a@b"),
    ("İLETİŞİM : 0532 000 00 00 & 0216 000 00 00", "İLETİŞİM : 0216 000 00 00"),
    # Listede sabit hat kaldıysa sütun başlığı da kalır
    ("Adı Soyadı Telefon No 1. Ali VELİ 0532-000-00-00 2. Ayşe CAN 0212-000-00-00",
     "Adı Soyadı Telefon No 1. Ali VELİ 2. Ayşe CAN 0212-000-00-00"),
    # Etiketi yalnız sütun başlığında olan, 0'sız yazılmış liste
    ("ADI ADRES TELEFON Ali VELİ Gül Cad. No:7 5320000000 Ayşe CAN Lale Sok. 5/3 5330000000 Can ER Köy 5420000000",
     "ADI ADRES TELEFON Ali VELİ Gül Cad. No:7 Ayşe CAN Lale Sok. 5/3 Can ER Köy"),
    # Alan kodu ayraç içinde, 0'sız; etiketi üst satırda
    ("İletişim Bilgileri\n(532) 000 00 00\n(0232) 000 00 00", "İletişim Bilgileri\n\n(0232) 000 00 00"),
])
def test_cep_telefonu_silinir(once, sonra):
    assert telefon_sil(once) == sonra
    assert telefon_sil(sonra) == sonra


@pytest.mark.parametrize("metin", [
    "Tel : 0 (212) 414 97 77 Faks: 0212 453 14 53",
    "0(212) 410 06 00 0(552) 410 06 00 Kent Rehberi",            # Bağcılar Belediyesi'nin kendi hattı
    "Kamulaştırma Müdürlüğünün 06.06.2014 tarih, 553419/5496-112242 sayılı yazısı",
    "2012 tarih ve TN:513180-7095 sayılı yazısı",
    "2011 gün, M.34.6.PEN.0.13.00.0523418454 sayılı yazısı",
    "24.04.2009 tarih ve 05320000000 sayılı yazısı",
    "05000346-25831 sayılı yazı",
    "TR47 0001 0022 5201 0536 9460 95 nolu hesap",
    "Uluhan Sokak No:1) Adres No: 5440340775",
    "(adres no:5184303310) nolu taşınmaz",
    "500 500 550 550 2001 - 3000 m² arasında",
    "500-750-1000-2000-3000 m2 alanlı parseller",
    "Telefon arızası: Adres No: 5440340775 park, Adres No: 5440340776 bahçe, vergi no 5440340777 olan",
    "Yazıda 5320000000 vergi numaralı mükellefin telefon borcu",
    "68.276.5070.F554.34114.08.05.03.05.50.02",
])
def test_baska_sayilara_dokunulmaz(metin):
    assert telefon_sil(metin) == metin


def test_havuza_telefon_girmez(tmp_path):
    d = Depo(tmp_path / "h.sqlite")
    k = Karar(belediye="istanbul-tuzla", kaynak_id="1", tarih="2024-09-02", karar_no=64, konu="Bilirkişi",
              metin="Ali VELİ 0532 000 00 00 seçildi")
    d.kaydet(k)
    assert d.getir(k.id).metin == "Ali VELİ seçildi"
    d.db.close()
    assert b"0532 000" not in (tmp_path / "h.sqlite").read_bytes()
