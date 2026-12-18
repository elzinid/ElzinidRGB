import os
import sys

# Antes de carregar o numpy: sem isso ele reserva ~470 MB para contas que não fazemos.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

if "--desinstalar" in sys.argv:
    from rgbhub.desinstalar import main
elif "--trocar" in sys.argv:
    from rgbhub.atualizar import trocar as main
else:
    from rgbhub.app import main

main()
