from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"baseline/urea_logistics_module")]
from urea_ml.delivery_service import estimate_delivery
if __name__=="__main__":
    for origin,dest in [("QAMES","BRPNG"),("OM_SUR_PROXY","INIXY"),("RUULU","MXVER"),("QAMES","MXVER")]:
        result=estimate_delivery(origin,dest,40000)
        print(json.dumps(result))
