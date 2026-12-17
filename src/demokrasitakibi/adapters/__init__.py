"""Belediye adaptörleri.

Her belediyenin kararları farklı biçimde yayınlanır. Bir adaptör, tek bir
kaynağı okuyup ortak `Karar` şemasına çevirir. Yeni belediye eklemek için:

1. `Adaptor` sınıfından türeyen bir sınıf yazın ve `kararlari_listele` metodunu doldurun.
2. Sınıfı aşağıdaki ADAPTORLER sözlüğüne ekleyin.
3. `data/belediyeler.json` içinde belediyenin "adaptor" alanına bu adı yazın.
"""
from .adalar import AdalarAdaptor
from .atasehir import AtasehirAdaptor
from .avcilar import AvcilarAdaptor
from .bagcilar import BagcilarAdaptor
from .base import Adaptor
from .basaksehir import BasaksehirAdaptor
from .bayrampasa import BayrampasaAdaptor
from .besiktas import BesiktasAdaptor
from .buyukcekmece import BuyukcekmeceAdaptor
from .catalca import CatalcaAdaptor
from .cekmekoy import CekmekoyAdaptor
from .cityplus import CityPlusAdaptor
from .edevlet import EDevletAdaptor
from .esenyurt import BeyogluAdaptor, EsenyurtAdaptor
from .esenler import EsenlerAdaptor
from .eyupsultan import EyupsultanAdaptor
from .fatih import FatihAdaptor
from .gungoren import GungorenAdaptor
from .ibb import IBBAdaptor
from .kagithane import KagithaneAdaptor
from .kartal import KartalAdaptor
from .ozet_pdf import (BahcelievlerAdaptor, KucukcekmeceAdaptor, SileAdaptor, SisliAdaptor,
                       SultanbeyliAdaptor, UmraniyeAdaptor)
from .sancaktepe import SancaktepeAdaptor
from .sariyer import SariyerAdaptor
from .pendik import PendikAdaptor
from .son_kararlar import BakirkoyAdaptor
from .sultangazi import SultangaziAdaptor
from .tuzla import TuzlaAdaptor
from .uskudar import UskudarAdaptor
from .zeytinburnu import ZeytinburnuAdaptor

ADAPTORLER: dict[str, type[Adaptor]] = {
    "tuzla_api": TuzlaAdaptor,
    "cityplus": CityPlusAdaptor,
    "ibb_api": IBBAdaptor,
    "besiktas_api": BesiktasAdaptor,
    "catalca_html": CatalcaAdaptor,
    "sultangazi_html": SultangaziAdaptor,
    "adalar_html": AdalarAdaptor,
    "atasehir_html": AtasehirAdaptor,
    "bagcilar_html": BagcilarAdaptor,
    "basaksehir_html": BasaksehirAdaptor,
    "eyupsultan_html": EyupsultanAdaptor,
    "fatih_html": FatihAdaptor,
    "bahcelievler_pdf": BahcelievlerAdaptor,
    "bayrampasa_tarayici": BayrampasaAdaptor,
    "beyoglu_form": BeyogluAdaptor,
    "kucukcekmece_pdf": KucukcekmeceAdaptor,
    "sile_pdf": SileAdaptor,
    "sisli_pdf": SisliAdaptor,
    "sultanbeyli_pdf": SultanbeyliAdaptor,
    "umraniye_pdf": UmraniyeAdaptor,
    "bakirkoy_son": BakirkoyAdaptor,
    "buyukcekmece_html": BuyukcekmeceAdaptor,
    "kagithane_html": KagithaneAdaptor,
    "esenyurt_form": EsenyurtAdaptor,
    "sariyer_tarayici": SariyerAdaptor,
    "kartal_tarayici": KartalAdaptor,
    "cekmekoy_saysis": CekmekoyAdaptor,
    "uskudar_api": UskudarAdaptor,
    "gungoren_pdf": GungorenAdaptor,
    "avcilar_pdf": AvcilarAdaptor,
    "edevlet_sorgu": EDevletAdaptor,
    # Yalnızca Türkiye IP'sinden açılanlar (kayıt defterinde "erisim": "türkiye")
    "pendik_arsiv": PendikAdaptor,
    "zeytinburnu_pdf": ZeytinburnuAdaptor,
    "esenler_html": EsenlerAdaptor,
    "sancaktepe_duyuru": SancaktepeAdaptor,
}

__all__ = ["Adaptor", "ADAPTORLER"] + [a.__name__ for a in ADAPTORLER.values()]
