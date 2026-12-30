"""Browser contract on an isolated, unmetered mock. Never loads the owner's profile."""
from pathlib import Path
import os,tempfile,threading,subprocess
import server,identity,pnvs
from waitress import create_server
from unittest.mock import patch
def fake(host,action,params,key,secret):
    assert host==pnvs.HOST and key==secret=='isolated'
    if action=='SendSmsVerifyCode': model={'BizId':'local-only'}
    else:model={'VerifyResult':'PASS' if params['VerifyCode']=='321789' else 'UNKNOWN'}
    return {'Success':True,'Code':'OK','Model':dict(model,OutId=params['OutId'])}
opts={'MEMBRANE_PNVS_ACCESS_KEY_ID':'isolated','MEMBRANE_PNVS_ACCESS_KEY_SECRET':'isolated',
      'MEMBRANE_PNVS_SIGN_NAME':'sample','MEMBRANE_PNVS_TEMPLATE_CODE':'100001','MEMBRANE_SMS_ENABLED':'1','MEMBRANE_SMS_PROVIDER':'pnvs',
      'MEMBRANE_PHONE_KEY':'temporary-testing-credentials-never-for-production'}
with tempfile.TemporaryDirectory(dir=os.environ.get("PORTAL_TEST_DIR")) as home,patch.dict(os.environ,opts),patch.object(identity,'_rpc',fake),patch('http.client.HTTPSConnection',side_effect=AssertionError('no network')):
    server.init(home,['http://127.0.0.1:18794'])
    app=create_server(server.app,host='127.0.0.1',port=18794)
    threading.Thread(target=app.run,daemon=True).start()
    try:subprocess.run(['node','test_sms_flow.cjs'],cwd=Path(__file__).resolve().parent,check=True)
    finally:app.close()
