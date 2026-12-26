"""Karar metinlerinden T.C. kimlik numaralarını, çevresindeki ibareyle birlikte siler.

Belediyeler kimi kararlarda kişileri kimlik numarasıyla tanımlıyor ("… T.C. kimlik numaralı Ali
Veli'nin yetkilendirilmesi"). Numara ve onu tanıtan ibare havuza, siteye ve tohum dosyalarına
girmez; kişinin adı ve kararın geri kalanı aynen kalır:

    "olarak 10000000146 TC Kimlik numaralı Ali Veli'nin"  → "olarak Ali Veli'nin"
    "Ali Veli (T.C. No: 10000000146), Ayşe Can"            → "Ali Veli, Ayşe Can"
    "Bilirkişi Adı Soyadı T.C. Kimlik No Telefon"          → "Bilirkişi Adı Soyadı Telefon"

Yarısı yıldızlı ("123******45"), eksik haneli ya da OCR'ın bozduğu numaralar, yanlarında T.C.
ibaresi varsa silinir. İbaresiz sayılarda yalnız sağlaması tutan 11 haneliler kimlik sayılır;
evrak, vergi, tapu ve telefon numaralarına dokunulmaz.
"""
from __future__ import annotations

import re

from .telefon import telefon_sil

_IZ = "\x00"  # silinen yerin işareti; boşluk ve noktalama yalnız burada toparlanır

_TC = r"(?<![^\W\d_])T\s?\.?\s?C(?:\s?[.,])?"
_NO = r"(?:n\s?[o0]\s?\.?(?:\s?su)?|num(?:arası|araları|aras|ara)?)(?![^\W\d_])"
_KIMLIK = r"kimlik\.?"
# Numaradan önce gelen etiket: "TC:", "T.C. No:", "T.C. Kimlik No:", "TCKN:", "T.C. K.NO"
_ETIKET = rf"(?:{_TC}\s*:?\s*(?:{_KIMLIK}\s*|K\s?\.\s?)?(?:{_NO})?|(?<!\w)TCK(?:N|\s?No)?\b|(?<!\w)TC\s?NO)"
# Numaradan sonra gelen sıfat: "T.C. Kimlik numaralı", "TC nolu", "T.C. kimlik no.lu", "Kimlik No' lu"
_LI = r"(?:n\s?[o0]\s?[.'’‘?´`]?\s?l[uıi]|num[aıu]r\w{0,2}l?[ıih])(?![^\W\d_])"
_NO_LU = r"n\s?[o0]\s?[.'’‘?´`]?\s?lu"
_SIFAT = rf"(?:{_TC}\s*:?\s*(?:{_KIMLIK}\s*)?{_LI}|(?:T\.G\.\s*)?{_KIMLIK}\s*{_LI})"
_MASKELI = r"(?:\d{0,5}(?:[*•]{2,}|[xX]{4,}|…\.*|\.{3,})[\d*•xX.…]*)"
# İbareli numara: tam, maskeli ya da bir-iki hanesi eksik/fazla
_NUMARA = rf"(?<![\w*])(?:{_MASKELI}|\d{{9,13}})(?!\w)"
_EKSIK = rf"(?<![\w*])(?:{_MASKELI}|\d{{5,13}})[!?^\"”“(]{{0,3}}"
_ON_BIR = r"[1-9]\d{10}(?!\d)"

_ONCE_SIFAT = re.compile(rf"(?i)(?:{_EKSIK}\s*,?\s*)(?:{_SIFAT})\s*,?")
_TC_ARADA = re.compile(rf"(?i){_TC}\s*{_NUMARA}\s*{_KIMLIK}\s*{_LI}\s*,?")
_YALIN_SIFAT = re.compile(  # numarasız kalmış ibare; Üsküdar'da "(T.C. Kimlik )", Zeytinburnu'nda "TCKN'lu"
    rf"(?i){_TC}\s*(?:{_KIMLIK}\s*)?(?:numaralı|{_NO_LU})(?![^\W\d_])\s*,?|(?<!\w)TCKN\s?['’]?\s?l[uı](?!\w)"
    rf"|(?<=\()[\s\x00]*{_TC}\s*{_KIMLIK}\s*(?=\))")
_KIMLIK_NO = re.compile(  # "(Kimlik numarası 123*****456)"; vergi, yapı ve asansör kimlik numaraları değil
    rf"(?i)(?<!vergi )(?<!yapı )(?<!asansör )(?<!\w)kimlik\s*{_NO}\s*:?\s*(?:{_MASKELI}|{_ON_BIR})")
_ONCE_ETIKET = re.compile(rf"(?i)(?<![\w*]){_MASKELI}\s*{_TC}\s*{_KIMLIK}\s*{_NO}(?:\s+ile\b)?")
# Kaynağın ya da eski sürümümüzün yıldızladığı numara: en az 9 karakter, en çok 5 hanesi açık
_YILDIZLI = re.compile(r"(?<![\w*])(?=[\d*]{9,13}(?![\d*]))\d{0,5}\*{4,}\d{0,5}(?!\w)"
                        r"|(?<![\w*])[1-9]\d\d \*\* \*\* \d\d \d\d(?!\w)")
_ETIKETLI = re.compile(rf"(?i){_ETIKET}\s*[:;.]?\s*(?:_+\s*)?(?:{_MASKELI}|{_ON_BIR})(?:\s*{_LI}(?=\s+[^\W\d_]))?")
_PARANTEZLI = re.compile(  # "(T.C. 10000000146) numaralı Ali Veli"
    rf"(?i)\(\s*{_ETIKET}\s*[:;.]?\s*(?:{_MASKELI}|{_ON_BIR})\s*\)\s*{_LI}\s*,?")
_NO_ETIKETLI = re.compile(  # "No" açıkça yazıyorsa bir-iki hanesi eksik/fazla okunanlar da
    rf"(?i)(?:{_TC}\s*:?\s*(?:{_KIMLIK}\s*{_NO}|{_NO})|(?<!\w)TCKN)\s*[:;.]?\s*(?:_+\s*)?\d{{9,13}}(?!\w)")
_CIPLAK = re.compile(rf"(?<!\d){_ON_BIR}")
# Üçer üçer ayrılmış yazım: "100 000 001 46" (Arnavutköy bilirkişi listeleri)
_ARALIKLI = re.compile(r"(?<![\d.,/-])(?<!\d )[1-9]\d\d \d{3} \d{3} \d\d(?![\d/-]|[.,]\d)")
# Tablo hücresi dar olduğu için ikiye bölünmüş yazım: "1000000014 6", "100000001 46" (Çubuk bilirkişi
# listeleri); parantez içinde başka yerden de bölünebilir: "(100 00000146)" (Haymana)
_BOLUNMUS = re.compile(r"(?<![\w.,/-])[1-9](?:\d{9}\s{1,4}\d|\d{8}\s{1,4}\d\d)(?![\d/-]|[.,]\d)"
                       r"|\(\s*[1-9]\d{2,7}\s\d{3,8}\s*\)")
# Adın ardında parantez içinde bir hanesi eksik yazılmış numara: "Ali VELİ (1000000014)"
_EKSIK_PARANTEZ = re.compile(r"(?<=[A-ZÇĞİÖŞÜ]{2})\s*\(\s*[1-9]\d{9}\s*\)")
# Aynı yerde hem ikiye bölünmüş hem OCR'da bir hanesi bozulmuş numara: "Ali VELİ (100 00000147)" (Haymana)
_BOLUNMUS_AD = re.compile(r"(?<=[A-ZÇĞİÖŞÜ]{2})\s*\((?=(?:\s*\d){11}\s*\))\s*[1-9]\d{2,7}\s\d{3,8}\s*\)")
# "1-10000000146 Ali VELİ": sıra numarasına bitişik; "T.C. No:(10000000146)": iki noktadan sonra parantezli
_SIRALI = re.compile(rf"(?<![\w./-])(\d{{1,2}}-){_ON_BIR}(?=\s+[^\W\d_]{{2}})")
_ETIKET_PARANTEZ = re.compile(rf"(?i){_ETIKET}\s*[:;.]?\s*\(\s*{_ON_BIR}\s*\)")
# Parantez içinde etiketli, bir-iki hanesi eksik ya da fazla: "Ali VELİ (T.C:100000001467)"
_ETIKET_HATALI = re.compile(rf"(?i){_ETIKET}\s*[:;.]?\s*\d{{9,13}}(?=\s*\))")
# Etiketli ama rakamları herhangi bir yerden bölünmüş numara: "Ali VELİ'ye (TC: 10000 000146)" (Kınık)
_ETIKET_BOLUNMUS = re.compile(rf"(?i){_ETIKET}\s*[:;.]?\s*[1-9](?:[ \t]?\d){{10}}(?![ \t]?\d)")
# Hesap tablosunun üslü yazıma çevirdiği numara: "4 Ali VELİ 1,00001E+10" (Elmadağ bilirkişi listeleri)
_USLU = re.compile(r"(?<![\w.,])[1-9][.,]\d{2,10}\s?E\+1[01](?!\w)")
# Bilirkişi ve kimlik listelerinde bir-iki hanesi eksik kalan numara: ardından ad ya da doğum tarihi gelir
_LISTE = re.compile(r"(?i)bilirkişi|T\.?\s?C\.?\s*kimlik")
_LISTE_EKSIK = re.compile(r"(?<![\w.,/-])[1-9]\d{8,9}(?!\d)(?=\s*\|?\s*(?:\d{1,2}\s+)?(?:[A-ZÇĞİÖŞÜ]{2}|\d\d[./]\d\d[./]\d{4}))")
_TC_KIMLIK = re.compile(rf"(?i){_TC}\s*{_KIMLIK}")
_BELGE_ONCE = re.compile(r"(?i)(?:(?<![^\W\d_]{3})\w[-./_]|[\d_]\w*|\b(?:tarih|gün)(?:li|lü)?(?:\s+ve)?\s*|\bsayı(?:sı)?\s*:?\s*|"
                         r"[:/][^\s]*|\be[-.]\s*)\Z")  # \Z: "$" satır sonundan öncesini de kabul eder, listedeki sıra no evrak no sanılır
_BELGE_SONRA = re.compile(r"(?i)\s*(?:-?\s*say[ıi]|[/.][\w]|-\w|[^\W\d_]|(?:nolu|numaralı)?\s*(?:hesap|evrak|IBAN)|TL\b|₺)")
_BASLIK = re.compile(rf"(?i)(?:{_TC}\s*(?:{_KIMLIK}\s*|K\s?\.\s?)?N\s?[O0]\b(?:\s?\.?\s?su\b)?|(?<!\w)TCKN\b)(?!\s?[.'’?]?\s?l[uıi]\b)"
                     r"[\s.:]*_*")
_SOYAD_TC = re.compile(rf"(?i)(?<=soyad)([ıi]?\s*:?\s*){_TC}(?:\s*(?:{_KIMLIK}\s*)?numaras[ıi]?)?(?=\s*(?:\d|tel|[A-ZÇĞİÖŞÜ]))")
_K_NO = re.compile(rf"(?i){_TC}\s*K\s?\.\s?NO\b")
# Numaralar çıkınca boşa düşen tanıtım: "isimleri ve T.C. kimlik bilgileri yer alan", "liste halinde
# T.C. Kimlik Numaraları ile birlikte ad ve soyadları", "adı soyadı, T.C. Kimlik numaraları ve baba adları"
_TANITIM = re.compile(rf"(?i)\s+ve\s+{_TC}\s*kimlik\s*(?:bilgileri|numaraları)(?=\s)|{_TC}\s*kimlik\s*numaraları\s+ile\s+birlikte\s+"
                      rf"|,\s*{_TC}\s*kimlik\s*numaraları(?=\s+ve\b)")


# Bunlardan hiçbiri yoksa metin olduğu gibi döner (kararların çoğu; hız için)
_ON_ELEME = re.compile(rf"\dE\+1[01]|(?<!\d){_ON_BIR}|(?<!\d)[1-9]\d\d \d{{3}} \d{{3}} \d\d(?!\d)|(?<!\d)[1-9]\d{{8,9}}(?:\s{{1,4}}\d|\s*\|?\s*(?:[A-ZÇĞİÖŞÜ]{{2}}|\d\d[./]))|\(\s*[1-9]\d{{2,9}}\s?\d{{0,8}}\s*\)|[*•]{{4}}|\*\* \*\*|[xX]{{4}}|TCK|[Tt]\s?\.?\s?[CcGg]\s?[.,]?\s*:?\s*(?:[Kk][iİıI][mM]|[Kk]\s?\.|[nN][oO0uU]|[(\d…])")


def gecerli(s: str) -> bool:
    """11 haneli sayının T.C. kimlik no sağlaması tutuyor mu?"""
    d = [int(c) for c in s]
    return (len(d) == 11 and d[0] != 0 and (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9]
            and sum(d[:10]) % 10 == d[10])


def _belge_mi(s: str, m: re.Match) -> bool:
    """Çevresi evrak sayısı, hesap no, kod parçası mı?"""
    once, sonra = s[max(0, m.start() - 25):m.start()], s[m.end():m.end() + 25]
    if re.search(r"[^\W\d_]{3,}$", once) and not re.search(r"\d\w*$", once):
        return False  # "BAKKAL10000000146": ada bitişik yazılmış
    return bool(_BELGE_ONCE.search(once) or
                (_BELGE_SONRA.match(sonra) and not re.match(r"\s", sonra)) or
                re.match(r"(?i)\s*-?\s*say[ıi]|\s+(?:(?:no\.?lu|numaralı)\s+)?(?:hesap|evrak|IBAN|TL\b)", sonra))


def _topla(s: str) -> str:
    """İşaretlerin çevresindeki artık boşluk, parantez ve noktalamayı toparlar."""
    z = _IZ
    s = re.sub(rf"[ \t]*{z}(?:[ \t]*{z})*", z, s)
    s = re.sub(rf"\(\s*{z}\s*[,;/]?\s*\)", z, s)                 # "(…)" boş kaldı
    s = re.sub(rf"[ \t]*{z}(?:[ \t]*{z})*", z, s)
    s = re.sub(rf"\(\s*{z}\s*[,;/-]?\s*", "(", s)               # "(…, 1/5 hisse)" → "(1/5 hisse)"
    s = re.sub(rf"\s*[,;/-]?\s*{z}\s*\)", ")", s)               # "(Muhtar/ …)" → "(Muhtar)"
    s = re.sub(rf"-\s?{z}\s?-", "-", s)                          # "Ali BAL -…- Tel"
    s = re.sub(rf"{z}\s*(?=[,.;:)'’‘”\"\n]|$)", "", s)
    s = re.sub(rf"(^|[\n(“\"]){z}\s*", r"\1", s)
    return re.sub(rf"{z}[ \t]*", " ", s)


def tc_sil(s: str) -> str:
    """Metindeki T.C. kimlik numaralarını ve onları tanıtan ibareleri siler."""
    if not s or not _ON_ELEME.search(s):
        return s
    ilk = s
    for desen in (_TC_ARADA, _PARANTEZLI, _ETIKET_PARANTEZ, _ONCE_SIFAT, _ETIKETLI, _NO_ETIKETLI, _ONCE_ETIKET, _KIMLIK_NO, _YALIN_SIFAT,
                  _YILDIZLI, _K_NO, _ETIKET_HATALI, _ETIKET_BOLUNMUS):
        s = desen.sub(_IZ, s)

    def ciplak(m: re.Match) -> str:
        sil = gecerli(m[0]) and not _belge_mi(s, m)
        return _IZ if sil else m[0]

    # Aralıklı yazılmış numara: sağlaması tutuyorsa ya da metin T.C. kimlik listesi içeriyorsa
    listeli = bool(_TC_KIMLIK.search(s))
    s = _ARALIKLI.sub(lambda m: _IZ if listeli or gecerli(m[0].replace(" ", "")) else m[0], s)
    s = _BOLUNMUS.sub(lambda m: _IZ if gecerli(re.sub(r"\D", "", m[0])) else m[0], s)
    s = _BOLUNMUS_AD.sub(_IZ, s)
    s = _EKSIK_PARANTEZ.sub(_IZ, s)
    s = _SIRALI.sub(lambda m: m[1] + _IZ if gecerli(m[0][len(m[1]):]) else m[0], s)
    if _LISTE.search(s):
        s = _USLU.sub(_IZ, s)
        s = _LISTE_EKSIK.sub(_IZ, s)
        s = _SIRALI.sub(lambda m: m[1] + _IZ, s)  # bilirkişi listesinde OCR'ın bir hanesini bozduğu numara
        # Listede tek başına kalmış, bir hanesi yanlış yazılmış numara: "2 10000000147 Ali VELİ"
        s = _CIPLAK.sub(lambda m: m[0] if _belge_mi(s, m) or not re.match(r"\s+[A-ZÇĞİÖŞÜ]{2}", s[m.end():]) else _IZ, s)
    s = _CIPLAK.sub(ciplak, s)
    if s == ilk:
        return ilk
    # Metinde kimlik numarası var: OCR'da bir hanesi bozulmuş 11 haneliler ve sütun başlıkları da çıkar
    s = _CIPLAK.sub(lambda m: m[0] if _belge_mi(s, m) or not _listede(s, m) else _IZ, s)
    s = _TANITIM.sub(lambda m: "" if m[0][0] in " ,\n" else _IZ, s)
    s = _BASLIK.sub(_IZ, s)
    s = _YALIN_SIFAT.sub(_IZ, s)
    s = _SOYAD_TC.sub(lambda m: m[1] + _IZ, s)
    s = re.sub(rf"(?i){_TC}\s*:?\s*(?={_IZ})", "", s)
    return _topla(s)


def _listede(s: str, m: re.Match) -> bool:
    """Kişi listesi satırı mı: solunda büyük harfle biten bir ad ya da sağında telefon/ad."""
    once, sonra = s[max(0, m.start() - 30):m.start()], s[m.end():m.end() + 30]
    return bool(re.search(r"[A-ZÇĞİÖŞÜ]{2,}\s*[-:(]?\s*$", once) or re.match(r"\s*\(?0?\s?5\d\d[ -]", sonra)
                or (_LISTE.search(s) and re.match(r"\s+[A-ZÇĞİÖŞÜ]{2}", sonra)))


def kisisel_sil(s: str) -> str:
    """Metindeki T.C. kimlik ve cep telefonu numaralarını siler."""
    return telefon_sil(tc_sil(s))


_ATLA = {"id", "kaynak_id", "url", "kaynak_url", "kaynak", "dosya_adi"}


def karari_temizle(k) -> bool:
    """Bir `Karar`ın bütün metin alanlarını yerinde temizler; bir şey silindiyse True."""
    degisti = False
    for alan in ("baslik", "konu", "metin", "halk_ozeti", "ham", "ozet_bilgi"):
        eski = getattr(k, alan)
        yeni = kisisel_sil(eski) if isinstance(eski, str) else tc_temizle(eski)
        if yeni != eski:
            setattr(k, alan, yeni)
            degisti = True
    return degisti


def tc_temizle(o):
    """dict/list/str içindeki bütün metinleri temizler; kimlik ve adres alanlarına dokunmaz."""
    if isinstance(o, str):
        return kisisel_sil(o) if re.search(r"\s", o) else o
    if isinstance(o, dict):
        return {k: v if k in _ATLA else tc_temizle(v) for k, v in o.items()}
    if isinstance(o, list):
        return [tc_temizle(v) for v in o]
    return o
