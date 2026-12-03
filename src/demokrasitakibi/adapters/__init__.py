"""Belediye adaptörleri.

Her belediyenin kararları farklı biçimde yayınlanır. Bir adaptör, tek bir
kaynağı okuyup ortak `Karar` şemasına çevirir. Yeni belediye eklemek için:

1. `Adaptor` sınıfından türeyen bir sınıf yazın ve `kararlari_listele` metodunu doldurun.
2. Sınıfı aşağıdaki ADAPTORLER sözlüğüne ekleyin.
3. `data/belediyeler.json` içinde belediyenin "adaptor" alanına bu adı yazın.
"""
from .adalar import AdalarAdaptor
from .atasehir import AtasehirAdaptor
from .bagcilar import BagcilarAdaptor
from .base import Adaptor
from .basaksehir import BasaksehirAdaptor
from .besiktas import BesiktasAdaptor
from .buyukcekmece import BuyukcekmeceAdaptor
from .catalca import CatalcaAdaptor
from .cityplus import CityPlusAdaptor
from .esenyurt import EsenyurtAdaptor
from .eyupsultan import EyupsultanAdaptor
from .fatih import FatihAdaptor
from .ibb import IBBAdaptor
from .kagithane import KagithaneAdaptor
from .ozet_pdf import (BahcelievlerAdaptor, KucukcekmeceAdaptor, SileAdaptor, SisliAdaptor,
                       SultanbeyliAdaptor, UmraniyeAdaptor)
from .son_kararlar import BakirkoyAdaptor
from .sultangazi import SultangaziAdaptor
from .tuzla import TuzlaAdaptor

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
    "kucukcekmece_pdf": KucukcekmeceAdaptor,
    "sile_pdf": SileAdaptor,
    "sisli_pdf": SisliAdaptor,
    "sultanbeyli_pdf": SultanbeyliAdaptor,
    "umraniye_pdf": UmraniyeAdaptor,
    "bakirkoy_son": BakirkoyAdaptor,
    "buyukcekmece_html": BuyukcekmeceAdaptor,
    "kagithane_html": KagithaneAdaptor,
    "esenyurt_form": EsenyurtAdaptor,
}

__all__ = ["Adaptor", "ADAPTORLER"] + [a.__name__ for a in ADAPTORLER.values()]
