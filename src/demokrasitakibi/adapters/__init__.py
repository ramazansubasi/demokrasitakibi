"""Belediye adaptörleri.

Her belediyenin kararları farklı biçimde yayınlanır. Bir adaptör, tek bir
kaynağı okuyup ortak `Karar` şemasına çevirir. Yeni belediye eklemek için:

1. `Adaptor` sınıfından türeyen bir sınıf yazın ve `kararlari_listele` metodunu doldurun.
2. Sınıfı aşağıdaki ADAPTORLER sözlüğüne ekleyin.
3. `data/belediyeler.json` içinde belediyenin "adaptor" alanına bu adı yazın.
"""
from .base import Adaptor
from .besiktas import BesiktasAdaptor
from .catalca import CatalcaAdaptor
from .ibb import IBBAdaptor
from .sultangazi import SultangaziAdaptor
from .tuzla import TuzlaAdaptor

ADAPTORLER: dict[str, type[Adaptor]] = {
    "tuzla_api": TuzlaAdaptor,
    "ibb_api": IBBAdaptor,
    "besiktas_api": BesiktasAdaptor,
    "catalca_html": CatalcaAdaptor,
    "sultangazi_html": SultangaziAdaptor,
}

__all__ = ["Adaptor", "ADAPTORLER", "BesiktasAdaptor", "CatalcaAdaptor", "IBBAdaptor",
           "SultangaziAdaptor", "TuzlaAdaptor"]
