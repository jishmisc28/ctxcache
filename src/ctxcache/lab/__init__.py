"""CtxCache benchmark lab.

Every result carries one of four evidence labels, and they are never averaged
together:

``SIMULATED``     documented provider rules applied to the request CtxCache sent.
``LOCAL_ENGINE``  a real model on this machine with a real prefix cache.
``LIVE``          a provider call made by this lab, with the usage it returned.
``RECORDED``      an older receipt already in the repository.
"""

EVIDENCE = ("SIMULATED", "LOCAL_ENGINE", "LIVE", "RECORDED")
