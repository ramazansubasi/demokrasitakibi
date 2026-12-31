"""Model yanıtının denetimi: uydurma sayı, muğlak ifade, doğrulanamayan mahalle.

Yerel modeller küçük olduğu için yanıt olduğu gibi kabul edilmez. Burada
yakalanan sorunlar modele geri bildirilip özet bir kez daha istenir.
"""
from __future__ import annotations

import re

from ..mahalle import mahalle_bul
from ..metin import kucuk

# Kılavuzdaki "Yazma" örneklerinden türetilmiş muğlak kalıplar
MUGLAK_KALIPLAR = [
    r"\bbir park ya da\b", r"\bya da oyun alanı\b", r"\bçeşitli\b", r"\bbazı (?:yer|alan|sokak|cadde|mahalle)",
    r"\bilgili (?:yer|alan|taşınmaz|parsel)", r"\bdüzenleme yapıldı\b", r"\bdüzenleme yapılacak\b",
    r"\bkullanımı değişti\b", r"\bbelirli bir\b", r"\bçeşitli konularda\b",
]
# Dolgu: metinde yazmayan amaç, gerekçe ya da fayda yorumu. Küçük modeller
# "son cümle etkiyi anlatsın" kuralını bilgi olmadığında bununla doldurur.
DOLGU_KALIPLAR = [
    r"\bbu (?:karar|düzenleme|değişiklik|isimlendirme|uygulama)\b[^.]*\b(?:için|amacıyla)\b[^.]*\b(?:alınmıştır|alındı|yapılmıştır|yapıldı|verilmiştir|verildi)\b",
    r"\bkatkı (?:sağla|sun)", r"\bkolaylaştır", r"\byaşam kalitesi", r"\bhayat kalitesi",
    r"\bönemli bir adım\b", r"\bfayda sağla", r"\bolumlu (?:katkı|etki)",
    # okura bilgi vermeyen açıklama cümleleri
    r"\badı geçmiyor\b", r"\byer geçmiyor\b", r"\bdoğrudan etki(?:si yok|lemiyor)",
]
# İçi boş sonuç cümlesi: "ücretler onaylandı" (sayı ya da somut bilgi olmadan)
BOS_SONUC = (r"\b(?:ücret(?:ler|leri)?|tarife(?:si|ler)?|usul ve esaslar(?:ı)?|esaslar(?:ı)?)\b"
             r"[^.]{0,40}\b(?:onaylandı|kabul edildi)\b")
# Halk Özeti'nin karakter sınırı (istemde de geçer)
EN_UZUN_OZET = 250
# Mevzuat atfı: okur için gereksiz uzunluk
MEVZUAT_KALIPLARI = [r"\b\d+ sayılı\b", r"\bkanun(?:u|unun|una)?\b", r"\b\d+\.? madde", r"\bmaddesi", r"\byönetmeli", r"\bbendi"]
# Büyük harfle yazılabilen ama ad olmayan sözcükler (uydurma ad denetiminde atlanır)
GENEL_ADLAR = {
    "belediye", "belediyesi", "belediyesinin", "büyükşehir", "meclis", "meclisi", "mahalle", "mahallesi",
    "mahalleleri", "sokak", "sokağı", "sokakları", "cadde", "caddesi", "bulvarı", "park", "parkı",
    "başkanlığı", "başkanı", "müdürlüğü", "ilçe", "ilçesi", "istanbul", "türkiye", "mah", "sok", "cad",
    # kısaltmaların açılımı: "Av." → Avukat, "Koop." → Kooperatifi
    "avukat", "doktor", "profesör", "vekili", "şirketi", "limited", "kooperatifi", "camii", "camisi",
}
# Hukuk dili: sade karşılığı olan sözcükler
HUKUK_DILI = ["mezkur", "müdürlüğünce", "tadilen", "istinaden", "binaen", "işbu", "muhtelif",
              # sıradan okurun bilmediği belediye/imar terimleri
              "aks", "aksı", "aksları", "akslarının", "tahsis", "tahsisi", "tahsisine", "iade", "iadesi",
              "müdürlüğüne", "müdürlüğe", "encümen", "havale", "tadilat", "meri"]


# Sonunda "2." gibi sıra sayısı kalan parça. "... No:14." ve "... 1.200." cümle sonudur.
# "M. Kemal", "Ord. Prof. Dr. ...", "Deri San. Tic. A.Ş. ..." kısaltmaları da cümleyi bitirmez.
_KISALTMA = re.compile(r"(?:^|[\s(\"“.])(?:[A-ZÇĞİÖŞÜ]|Dr|Av|Prof|Doç|Ord|Yrd|Op|Uz|Dt|Müh|Mim|Sn|St|San|Tic|Ltd|İnş|Şti|Org|Alb|Yzb|Ütğm|Mah|Cad|Sok)\.$")
_SIRA_SAYISI = re.compile(r"(?:^|[\s(\"“])\d{1,3}\.$")


def cumleler(s: str) -> list[str]:
    # "2.400", "m²'lik", "Dr." gibi noktalar cümle sonu sayılmaz
    parca = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9\"“])", s.strip())
    sonuc: list[str] = []
    for p in parca:
        # "2. Etap 3. Bölge", "50. Yıl" gibi sıra sayılarından sonra cümle bitmez
        if sonuc and (_SIRA_SAYISI.search(sonuc[-1]) or _KISALTMA.search(sonuc[-1])):
            sonuc[-1] += " " + p
        else:
            sonuc.append(p)
    return [p for p in sonuc if p.strip()]


def _rakam(s: str) -> str:
    return re.sub(r"[.,\s]", "", s)


def sayilar(s: str) -> set[str]:
    """Metindeki sayılar, binlik/ondalık ayıraçları atılmış halde ("2.400" → "2400")."""
    return {_rakam(m) for m in re.findall(r"\d+(?:[.,]\d+)*", s)}


def uydurma_sayilar(ozet: str, kaynak: str) -> list[str]:
    """Özette geçip kaynak metinde geçmeyen sayılar."""
    kaynakta = sayilar(kaynak)
    # "2026/118" gibi bitişik yazımlar ve tarih parçaları için ham rakam dizisi de aranır
    duz = re.sub(r"[.,\s]", "", kaynak)
    sonuc = []
    for m in re.findall(r"\d+(?:[.,]\d+)*", ozet):
        r = _rakam(m)
        if r in kaynakta or (len(r) >= 3 and r in duz):
            continue
        # tarih biçim farkı: "2026-11-05" kaynağında özetteki "05.11.2026"
        if re.fullmatch(r"\d{1,2}[.]\d{1,2}[.]\d{4}", m):
            g, a, y = m.split(".")
            if f"{y}-{int(a):02d}-{int(g):02d}" in kaynak:
                continue
        sonuc.append(m)
    return sonuc


def json_artigi(ozet: str) -> bool:
    """Küçük modeller bazen JSON'u bozup alan adlarını özetin içine taşır."""
    return bool(re.search(r"[\"“”]\s*(ozet|mahalleler|ozet_belirsiz|ilce|mahalle)\s*[\"“”]\s*:", ozet))


def muglak_ifadeler(ozet: str) -> list[str]:
    k = kucuk(ozet)
    bulunan = [re.search(x, k).group(0) for x in MUGLAK_KALIPLAR if re.search(x, k)]
    bulunan += [w for w in HUKUK_DILI if re.search(r"\b" + w + r"\b", k)]
    return bulunan


def resmi_olmayan_mahalleler(ozet: str, bilinen: list[str]) -> list[str]:
    """Özette "X Mahallesi" diye geçen ama ilçenin resmî mahalle listesinde olmayan adlar (ör. tapudaki "Merkez")."""
    if not bilinen:
        return []
    def bosluksuz(x: str) -> str:  # "50. Yıl" ile "50.Yıl" aynı ad
        return re.sub(r"\.\s*", ".", kucuk(x))
    resmi = {bosluksuz(b) for b in bilinen}
    bulunan = re.findall(r"((?:\d+\.\s?)?[A-ZÇĞİÖŞÜ][\wçğıöşü]*(?: [A-ZÇĞİÖŞÜ][\wçğıöşü]*)?) Mah(?:allesi|\.)", ozet)
    sonuc = []
    for ad in bulunan:
        son = ad.split()[-1]
        if bosluksuz(ad) not in resmi and bosluksuz(son) not in resmi:
            sonuc.append(ad)
    return sonuc


def bos_sonuc(ozet: str) -> bool:
    """Özet yalnızca "ücretler onaylandı" gibi içi boş bir sonuç söylüyor ve hiç sayı içermiyor mu?"""
    yilsiz = re.sub(r"\b(?:19|20)\d\d\b", "", ozet)  # "2026 ücretleri" somut bilgi sayılmaz
    return bool(re.search(BOS_SONUC, kucuk(ozet))) and not re.search(r"\d", yilsiz)


def mevzuat_atiflari(ozet: str) -> list[str]:
    k = kucuk(ozet)
    return [re.search(x, k).group(0) for x in MEVZUAT_KALIPLARI if re.search(x, k)]


# Özette kısaltmasıyla yazılabilen kurumlar: kısaltma → metinde aranacak açık yazım
KISALTMALAR = {"ibb": "büyükşehir", "iski": "su ve kanalizasyon", "toki": "toplu konut", "afad": "afet"}


def _sapkasiz(s: str) -> str:
    return s.translate(str.maketrans("âîû", "aiu"))


def _metinde_var(ad: str, kucuk_kaynak: str) -> bool:
    """Ad (ya da kökü, kısaltmasının açılımı) kaynakta geçiyor mu? "Parseldeki" → "parsel", "Nikah" → "nikâh"."""
    a, k = _sapkasiz(kucuk(ad)), _sapkasiz(kucuk_kaynak)
    if a in GENEL_ADLAR or a in k:
        return True
    if a in KISALTMALAR and KISALTMALAR[a] in k:
        return True
    # Türkçe ekler: ilk 5 harf metinde bir sözcüğün başında geçiyorsa aynı sözcüktür
    return len(a) >= 6 and re.search(r"\b" + re.escape(a[:5]), k) is not None


def metinde_olmayan_adlar(ozet: str, kaynak: str) -> list[str]:
    """Özette büyük harfle geçen (cümle başı olmayan) ama kaynak metinde bulunmayan adlar.

    Küçük modeller istemdeki örnek adları (ör. "Şifa Parkı") özete taşıyabiliyor.
    Ekler kesme işaretinden atılır: "Aydınlı'da" → "Aydınlı".
    """
    k = kucuk(kaynak)
    sonuc = []
    for c in cumleler(ozet):
        for m in list(re.finditer(r"[A-ZÇĞİÖŞÜ][A-Za-zÇĞİÖŞÜçğıöşüâîû]+(?:['’][a-zçğıöşü]+)?", c))[0:]:
            if m.start() == 0 or c[:m.start()].strip() in ('"', "“"):
                continue
            ad = re.split(r"['’]", m.group(0))[0]
            if len(ad) >= 3 and not _metinde_var(ad, k):
                sonuc.append(ad)
    return sorted(set(sonuc))


def kisalt(ozet: str, en_fazla_cumle: int = 2, en_uzun: int = EN_UZUN_OZET) -> str:
    """Baştan, sınırları aşmayacak kadar cümle tutar; ilk cümle her zaman kalır."""
    cs = cumleler(ozet)
    kalan = cs[:1]
    for c in cs[1:en_fazla_cumle]:
        if len(" ".join(kalan + [c])) > en_uzun:
            break
        kalan.append(c)
    return " ".join(kalan)


def dolgu_cumleleri(ozet: str) -> list[str]:
    """Dolgu kalıbı içeren cümleler."""
    return [c for c in cumleler(ozet) if any(re.search(x, kucuk(c)) for x in DOLGU_KALIPLAR)]


def dolguyu_at(ozet: str) -> str:
    """Dolgu cümlelerini çıkarır; geriye cümle kalmazsa özeti olduğu gibi bırakır."""
    kalan = [c for c in cumleler(ozet) if c not in dolgu_cumleleri(ozet)]
    return " ".join(kalan) if kalan else ozet


def mahalle_dogrula(mahalle: str, metin: str, bilinen: list[str]) -> str | None:
    """Mahalle metinde mahalle olarak anılıyorsa (ve biliniyorsa listedeki yazımıyla) döndürür."""
    ad = re.sub(r"\s+(mahallesi|mahalle|mah\.?|mh\.?)$", "", mahalle.strip(), flags=re.I).strip()
    if not ad or len(ad) > 40:
        return None
    if bilinen:
        eslesen = mahalle_bul(metin, bilinen)
        for b in eslesen:
            if kucuk(b) == kucuk(ad):
                return b
        return None
    # Mahalle listesi olmayan belediyeler: adın metinde "Mahallesi" ile geçmesi yeterli
    return ad if mahalle_bul(metin, [ad]) else None


def ilce_dogrula(ilce: str, metin: str, ilceler: dict[str, str]) -> str | None:
    """İlçe adını (ilceler: küçük harfli ad → kod) koda çevirir; ad metinde geçmiyorsa None."""
    k = kucuk(ilce.strip()).removesuffix(" ilçesi").strip()
    if k not in ilceler:
        return None
    return ilceler[k] if k in kucuk(metin) else None



# -- kişi adları ---------------------------------------------------------------
# Resmî yazıda kişi adı çoğunlukla "Ad SOYAD" biçimindedir: soyadı büyük harf.
_BUYUK = "A-ZÇĞİÖŞÜÂÎÛ"
_KUCUK = "a-zçğıöşüâîû"
# Soyadı gibi büyük yazılan ama ad olmayan sözcükler (kısaltmalar dahil)
_SOYAD_DEGIL = {
    "KARAR", "KARARI", "TEKLİF", "TEKLİFİ", "KONUSU", "TARİHİ", "SAYI", "MECLİS", "MECLİSİ", "BELEDİYE",
    "BELEDİYESİ", "BAŞKANLIĞI", "ÜYELER", "TEŞKİL", "EDEN", "ZEVAT", "KOMİSYON", "GÖRÜŞÜ", "RAPORU", "MAHALLESİ",
    "SOKAK", "SOKAĞI", "CADDESİ", "CAD", "SOK", "MAH", "ADA", "PARSEL", "PAFTA", "LTD", "ŞTİ", "İLGİ", "EKLER",
    "İMAR", "PLANI", "TUZLA", "İSTANBUL", "İBB", "UİP", "NİP", "KAT", "BLOK", "HAKKINDA", "TEKLİFİN", "ÖZÜ",
    "ARZ", "OLUNUR", "DİVAN", "KÂTİBİ", "KATİBİ", "SAYFA", "MÜDÜRLÜĞÜ", "BAŞKANI", "ÜYESİ", "PARKI", "CAMİİ",
    "OKULU", "OSB", "SGK", "KDV", "TOKİ", "AVM", "TMMOB", "TOPLAMI", "TOPLAM", "GENEL", "ÖZEL", "BÜTÇE",
    "GİDER", "GELİR", "TABLO", "TABLOSU", "LİSTE", "LİSTESİ", "GÖRÜLDÜ", "AYEDAŞ", "İSKİ", "İGDAŞ", "TEİAŞ",
    "TCDD", "PTT", "AFAD", "SİTESİ", "VE", "İLE", "DE", "DA", "ADI", "AÇIKLAMA", "SIRA", "KODU", "TEKMER",
    "OYBİRLİĞİYLE", "OYÇOKLUĞUYLA", "AŞ", "AK", "CHP", "MHP", "İYİ", "PARTİ", "TEDAŞ", "DEM", "HDP", "KARARLAŞTIRILMIŞTIR", "GİSBİR", "TUGS", "RAPORU",
    "KDGPA", "KDGA", "ÖPA", "İZBAN", "ESHOT", "İZSU", "ASKİ", "EGO", "MADDE", "GELİRİ", "MEMURU", "YÖNETMELİĞİN",
    "ONAY", "OKUL",
}
# Adın yerinde durabilecek ama ad olmayan sözcükler
_AD_DEGIL = {
    "sayın", "sn", "av", "dr", "prof", "doç", "op", "uzm", "müh", "mimar", "meclis", "üyesi", "üyeleri",
    "üyeliklerine", "belediye", "belediyesi", "başkanı", "başkanımız", "başkan", "başkanvekili", "vekili", "vekil",
    "müdürü", "mahallesi", "sokak", "sokağı", "caddesi", "ilçe", "ilçesi", "tuzla", "istanbul", "komisyonu",
    "üye", "katip", "kâtip", "divan", "kâtibi", "katibi", "ve", "ile", "bay", "bayan", "merhum", "şehit",
    "teklif", "karar", "konusu", "tarafından", "hakkında", "adına", "vatandaş", "vatandaşımız", "muhtarı",
    "muhtar", "sahibi", "maliki", "karşılık", "gemi", "değişik", "kurum", "borçlanma", "türkiye", "cumhuriyeti",
    "merkezi", "mahalle", "sorumlusu", "mülkiyeti", "mahsuben", "şefi", "sporcusu", "yardımcısı", "temsilcisi", "antrenörü", "hakemi", "oturumunda", "siciline", "göre", "dağılımı",
}
# "Vekilliğine", "Üyeliklerine" gibi makam ekli sözcükler ad değildir
_MAKAM_EKI = re.compile(r"(?:l[iıuü][kğ](?:[iıuü]ne|[eı]|lerine|larına)|lerine|larına|lerinden|larından)$")
# Komisyon raporunun altındaki üye listesi: "Türel AĞYOL (Kom.Bşk.), ... K A R A R :"
_KOMISYON_LISTESI = re.compile(r"(?s)KOM[İI]SYONU(?:\s+RAPORU)?\s*:\s*(?=[^:]{0,600}\((?:Kom|Üye|Rpr|İzinli))[^:]{0,600}?(?=K\s?A\s?R\s?A\s?R\s*:)")
# Rapor imzasındaki "(Üye)", "(Kom.Bşk.)" gibi görev notlu adlar
_GOREV_NOTU = re.compile(r"[^,()]{0,40}\((?:Kom\.?\s?Bşk|Üye|Rpr|Raportör|Başkan|İzinli|[^()]{0,30}Müdür)[^)]*\)")


# İmza bloğu: karar ya da rapor cümlesi bittikten sonra virgülsüz, görev adlarıyla karışık ad dizisi
# ("... kabul edildi. Ertan IŞIK Meclis 1. Başkan V. Ece YILMAZ Divan Kâtibi", "Lokman ERTÜRK ... Kâtip Üye")
_IMZA_ADI = rf"(?:(?:[{_BUYUK}][{_KUCUK}]*\.?\s*){{1,3}}[{_BUYUK}]{{2,}}(?:[ -][{_BUYUK}]{{2,}})?)"
_IMZA_GOREVI = (r"(?:(?:Meclis|Belediye|Komisyon|Divan)?\s*(?:\(?[\dI]+\)?\s?\.?\s*)?"
                r"(?:Başkan(?:ı|\s*V(?:\.|ekili))?|(?:Y\.\s?)?[Kk][âa]ti(?:p(?:\s+Üye)?|bi)|Üye)(?![\w’']))")
_IMZA_BLOGU = re.compile(
    rf"(?:(?<=[.”\"])|(?<=edildi)|(?<=verildi)|(?<=olunur)|(?<=ederiz))\s*"
    rf"(?=(?:{_IMZA_GOREVI}\s*)*{_IMZA_ADI}\s+(?:{_IMZA_ADI}|{_IMZA_GOREVI}))"
    rf"(?:(?:{_IMZA_GOREVI}|{_IMZA_ADI})(?:\s+|$)){{3,}}")
# Elmadağ biçimi: baştaki yoklama listesi "MEC.BAŞK. : Ad SOYAD ÜYE...: Ad SOYAD ..."
_YOKLAMA = re.compile(r"(?s)MEC\.\s*BAŞK.{0,2500}?(?=Belediye\s+Meclisi\s+5393|GÜNDEM\s*:|K\s?A\s?R\s?A\s?R\b(?!\s+(?:NO|TARİH)))")
# Kararın konusu olmayan adlar: havaleyi öneren oturum başkanı, komisyon toplantısına katılanlar, söz alanlar
_USUL_ADLARI = [
    re.compile(r"Meclis\s+(?:\d\s?\.?\s*)?Başkan(?:ı|\s*V(?:\.|ekili))\s+(?:Sayın\s+)?[^,;:]{3,50}?['’]\s?[ıiuü]n\s+(?:sözlü|şifahi)\s+öner[ig]"),
    re.compile(r"Belediye\s+Başkanı\s+[^,;:]{3,50}?['’]\s?[ıiuü]n\s+başkanlığı\s+altında"),
    re.compile(r"Toplantıya\s[^.;:]{3,300}?\skatılma(?:dı|dılar|mıştır)"),
    # Ankara Büyükşehir komisyon raporunun altındaki imzalar
    re.compile(r"(?s)(?<=onayına arz olunur\.)(?:(?!T\.C\.).){10,900}?(?=T\.C\.|$)"),
    re.compile(r"(?s)Toplantı(?:da|ya)\s(?:(?!Toplantı).){0,300}?hazır\s+bulundu(?:lar)?"),
    re.compile(r"(?s)Komisyonu\s+Başkanı\s(?:(?!Toplantı).){0,700}?birlikte\s+toplandı"),
    re.compile(r"(?s)Grubu\s+adına\s.{0,500}?söz\s+al(?:dı|dılar|mıştır)"),
]
# Oy listesi: "34 RED (Belediye Meclis Üyeleri ...)", "oy birliği ile (Başkan ..., üyeler: ...) kabul edildi"
_OY_LISTESI = re.compile(r"(?:RED|KABUL|ÇEKİMSER|[Rr]et|[Kk]abul|[Çç]ekimser|birliği\s+ile|çokluğu\s+ile)\s*\(([^()]{120,})\)")


def _oy_listesini_at(m: re.Match) -> str:
    # az sayıda ad varsa bu bir görevlendirme olabilir, kalsın
    return " " if len(re.findall(rf"[{_KUCUK}]\s+[{_BUYUK}]{{2,}}", m.group(1))) >= 6 else m.group(0)


def _kisi_bolumu(metin: str) -> str:
    """Kararın kişi adı aranacak bölümü.

    Toplantıya katılan üyelerin listesi (baştaki "... iştiraki ile toplandı")
    ve sondaki imza bloğu (başkan, kâtipler) her kararda tekrar eder; bunlar
    kararın konusu değildir ve atılır.
    """
    m = metin
    bas = re.search(r"(?is)(?:iştirak|katılım)\w*\s+ile\s+toplandı\.?", m[:8000])
    if bas:
        m = m[bas.end():]
    else:
        # eski biçim (2011 dolayı): "teşkil eden zevat Meclis 1'nci Başkan Vekili X'in Başkanlığında;
        # Üyelerden, A.ÇABUK - Fuat KİNSİZ - ... Ö N E R İ :"
        m = re.sub(r"(?is)(?:teşkil eden zevat\s*)?(?:meclis\s+\d\S*\s+başkan\s+vekili|belediye\s+başkanı)[^;]{0,120}?"
                   r"başkanlığında\s*;?\s*üyelerden.{0,3000}?"
                   r"(?=Ö\s?N\s?E\s?R\s?İ|T\s?E\s?K\s?L\s?İ\s?F|K\s?A\s?R\s?A\s?R\s*:)", " ", m, count=1)
    # sayfa başlarında tekrarlanan "Belediye meclisini teşkil eden zevat -Sayfa iki-"
    m = re.sub(r"(?is)teşkil eden zevat\s*-?\s*sayfa\s*-?\s*\S+\s*-?", " ", m)
    # Sultangazi biçimi: kararın altında "KARARDA HAZIR BULUNANLAR: (Yoklama Listesi) ..." ve imzalar
    hazir = re.search(r"KARARDA\s+HAZIR\s+BULUNANLAR", m)
    if hazir:
        m = m[:hazir.start()]
    son = None
    for son in re.finditer(r"(?:[Kk]ararla[şŞ]t[ıI]r[ıI]l|KARARLAŞTIRIL|[Kk]arar veril|[Kk]arar alın)\w*\.?", m):
        pass
    if son is not None:
        m = m[:son.end()]
    m = _KOMISYON_LISTESI.sub(" ", m)
    m = _YOKLAMA.sub(" ", m)
    m = _IMZA_BLOGU.sub(" ", m)
    m = _OY_LISTESI.sub(_oy_listesini_at, m)
    for kalip in _USUL_ADLARI:
        m = kalip.sub(" ", m)
    # "Bu konuda Yazı İşleri Müdür Vk. Ad SOYAD'ın hazırladığı rapor okundu": raporu yazan memur kararın konusu değil
    m = re.sub(r"(?is)\bbu\s+konuda[^:]{0,160}?hazırladığı\s+rapor\s+okundu\.?", " ", m)
    m = re.sub(r"\b(Dr|Av|Sn|Prof|Doç|Müh)\.(?=\S)", r"\1. ", m)  # "Dr.Şadi" → "Dr. Şadi"
    return _GOREV_NOTU.sub(" ", m)


def _baslik(s: str) -> str:
    return "-".join(p[:1] + kucuk(p[1:]) for p in s.split("-"))


def _ad_mi(w: str) -> bool:
    return (bool(re.fullmatch(rf"[{_BUYUK}][{_KUCUK}]+", w)) and kucuk(w) not in _AD_DEGIL
            and not _MAKAM_EKI.search(kucuk(w)))


def kisi_adlari(metin: str) -> list[str]:
    """Karar metninin asıl bölümünde adı geçen kişiler, "Ad Soyad" yazımıyla.

    "Ali Ekber KIZILKAN" gibi büyük harfli soyadları ve "Sayın Ad Soyad" kalıbı
    aranır. Katılımcı listesi ve imza bloğundaki adlar alınmaz.
    """
    if not metin:
        return []
    m = _kisi_bolumu(metin)
    bulunan: list[str] = []
    for s in re.finditer(rf"(?<![{_KUCUK}{_BUYUK}])([{_BUYUK}]{{2,}}(?:[ -][{_BUYUK}]{{3,}})?)(?![{_KUCUK}{_BUYUK}])", m):
        soyad = s.group(1)
        parca = re.split(r"[ -]", soyad)
        if (any(p in _SOYAD_DEGIL for p in parca) or m[s.end():s.end() + 1].isdigit() or not re.search(r"[AEIİOÖUÜ]", parca[0])
                or re.fullmatch(r"[IVX]+", parca[0])):  # "YAYLA II" gibi Roma rakamları
            continue
        onceki = m[max(0, s.start() - 60):s.start()]
        if not onceki.endswith((" ", "\n")):
            continue
        kelimeler = onceki.replace(",", ", ").split()
        ad: list[str] = []
        for w in reversed(kelimeler[-2:]):
            w2 = re.sub(r"^\d+\s*[-.)]\s*", "", w.lstrip("(\"“"))  # "1-Derviş" → "Derviş"
            if w2.endswith((",", ";", ":", ".")) or not _ad_mi(w2):
                break
            ad.insert(0, w2)
            if w2 != w:
                break
        if not ad:
            continue
        bulunan.append(" ".join(ad) + " " + " ".join(_baslik(p) for p in soyad.split()))
    for t in re.finditer(rf"(?:Sayın|Sn\.|Meclis Üyesi|Muhtarı)\s+((?:[{_BUYUK}][{_KUCUK}]+\s+){{1,2}}[{_BUYUK}][{_KUCUK}]+)", m):
        sozcuk = [w for w in t.group(1).split() if _ad_mi(w)]
        if len(sozcuk) >= 2:
            bulunan.append(" ".join(sozcuk))
    # tekrarları ve bir başkasının parçası olan kısa yazımları ("Eren Ali" ⊂ "Eren Ali Bingöl") at
    sonuc: list[str] = []
    for b in bulunan:
        kb = kucuk(b)
        if any(kb == kucuk(x) or f" {kb} " in f" {kucuk(x)} " for x in sonuc):
            continue
        sonuc = [x for x in sonuc if f" {kucuk(x)} " not in f" {kb} "]
        sonuc.append(b)
    return sonuc


def eksik_kisi_adlari(ozet: str, kaynak: str) -> list[str]:
    """Karar metninin asıl bölümünde adı geçen ama özette yazılmamış kişiler.

    Ad ve soyadı birlikte aranır; "Ali Ekber Kızılkan" için "Ali Kızılkan" da yeter.
    """
    oz = re.sub(r"\s+", " ", kucuk(ozet))
    eksik = []
    for ad in kisi_adlari(kaynak):
        p = kucuk(ad).split()
        if " ".join(p) in oz or f"{p[0]} {p[-1]}" in oz:
            continue
        eksik.append(ad)
    return eksik


def ozet_siniri(kaynak: str) -> int:
    """Özetin karakter sınırı: kişi adları sınıra sayılmaz."""
    return EN_UZUN_OZET + sum(len(a) + 2 for a in kisi_adlari(kaynak))
