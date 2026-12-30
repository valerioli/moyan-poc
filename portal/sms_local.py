"""Windows-only, per-user secret storage for the isolated PNVS application."""
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import json,secrets,os,threading
ROOT=Path(os.environ.get('MOYAN_PRIVATE_DIR') or Path(__file__).resolve().parent.parent/'.private')
CONFIG=ROOT/'短信认证.dpapi'
POLICY='{"Version":"1","Statement":[{"Effect":"Allow","Action":["dypns:SendSmsVerifyCode","dypns:CheckSmsVerifyCode"],"Resource":"*"}]}'
class Blob(ct.Structure):
    _fields_=[('size',wt.DWORD),('data',ct.c_void_p)]
def protect(raw,decode=False):
    if os.name!='nt':raise OSError('Windows required')
    buf=ct.create_string_buffer(raw)
    plain=Blob(len(raw),ct.addressof(buf))
    result=Blob()
    fn=ct.windll.crypt32.CryptUnprotectData if decode else ct.windll.crypt32.CryptProtectData
    if not fn(ct.byref(plain),None,None,None,None,1,ct.byref(result)):
        raise OSError('保管服务不可用')
    try:return ct.string_at(result.data,result.size)
    finally:
        ct.memset(result.data,0,result.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(result.data))
        ct.memset(ct.addressof(buf),0,len(raw))

def save(user,secret,sign):
    phone_key=secrets.token_urlsafe(48)
    if CONFIG.is_file():phone_key=read()['MEMBRANE_PHONE_KEY']
    profile={'MEMBRANE_SMS_PROVIDER':'pnvs','MEMBRANE_SMS_ENABLED':'1',
       'MEMBRANE_PNVS_ACCESS_KEY_ID':user,'MEMBRANE_PNVS_ACCESS_KEY_SECRET':secret,
       'MEMBRANE_PNVS_SIGN_NAME':sign,'MEMBRANE_PNVS_TEMPLATE_CODE':'100001',
       'MEMBRANE_SMS_DAILY_LIMIT':'20','MEMBRANE_PHONE_KEY':phone_key}
    tmp=CONFIG.with_suffix('.tmp')
    tmp.write_bytes(protect(json.dumps(profile).encode()))
    tmp.replace(CONFIG)
def read():
    return json.loads(protect(CONFIG.read_bytes(),True))

lock=threading.Lock()
loaded=-1
def apply():
    global loaded
    with lock:
        ts=CONFIG.stat().st_mtime_ns if CONFIG.is_file() else 0
        if ts==loaded:return
        os.environ['MEMBRANE_SMS_ENABLED']='0'
        if ts:
            try:
                profile=read()
                for name in ('MEMBRANE_PHONE_KEY','MEMBRANE_PNVS_ACCESS_KEY_ID','MEMBRANE_PNVS_ACCESS_KEY_SECRET','MEMBRANE_PNVS_SIGN_NAME','MEMBRANE_PNVS_TEMPLATE_CODE'):
                    os.environ[name]=profile[name]
                os.environ.update(MEMBRANE_SMS_DAILY_LIMIT='20',MEMBRANE_SMS_PROVIDER='pnvs',MEMBRANE_SMS_ENABLED='1')
            except Exception:return
        loaded=ts
def setup():
    import tkinter as tk
    from tkinter import ttk,messagebox
    import webbrowser,re
    ct.windll.user32.SetProcessDPIAware()
    win=tk.Tk()
    win.title('膜研  ·  仅本机配置')
    win.configure(bg='#f6f8fb')
    win.resizable(False,False)
    area=tk.Frame(win,padx=28,pady=22,bg='white')
    area.pack(padx=10,pady=10)
    def label(text,sz=11,weight='normal',color='#243957'):
        widget=tk.Label(area,text=text,bg='white',anchor='w',justify='left',fg=color,font=('Microsoft YaHei UI',sz,weight))
        widget.pack(fill='x',pady=4)
        return widget
    label('手机验证码',19,'bold')
    label('阿里云号码认证   /   中国大陆 +86   /   24 小时最多 20 条',11,'normal','#22635a')
    label('1    创建权限策略  MembraneSmsVerify',12,'bold')
    label('在 RAM 控制台打开「权限管理 → 权限策略 → 创建权限策略」。\n选「脚本编辑」，粘贴下方按钮复制的策略。',10)
    row=tk.Frame(area,bg='white');row.pack(fill='x',pady=4)
    def button(where,text,fn):
        b=tk.Button(where,text=text,command=fn,bg='#edf3fb',fg='#133563',font=('Microsoft YaHei UI',10),relief='flat',padx=12,pady=5,cursor='hand2')
        b.pack(side='left',padx=(0,8))
        return b
    def copy():
        win.clipboard_clear();win.clipboard_append(POLICY);copied.configure(text='已复制两项权限脚本')
    copied=button(row,'复制两项权限脚本',copy)
    button(row,'打开 RAM 控制台  ↗',lambda:webbrowser.open('https://ram.console.aliyun.com/policies'))
    label('2    创建专用 RAM 用户  membrane-sms',12,'bold')
    label('在「身份管理 → 用户」新建用户，只启用 API 访问。\n给该用户授予刚创建的自定义策略，在「认证管理」创建 AccessKey。',10)
    label('3    将该用户的凭据粘贴到这里',12,'bold')
    label('仅保存在当前 Windows 用户的加密文件中。请勿填写主账号密钥。',10)
    inputs=[]
    for name in ['AccessKey ID','AccessKey Secret']:
        label(name,10)
        field=tk.Entry(area,width=56,show='●',font=('Consolas',12),relief='solid',borderwidth=1)
        field.pack(fill='x',ipady=6);inputs.append(field)
    row=tk.Frame(area,bg='white');row.pack(fill='x',pady=(14,4))
    sign=ttk.Combobox(row,width=16,state='readonly',values=['恒创联众','恒创联众科技','北京恒创联众','恒锐创岳','恒锐创岳科技','北京恒锐创岳'])
    sign.current(0);sign.pack(side='left')
    tk.Label(row,text='  登录 / 注册模板  100001     有效期 5 分钟',font=('Microsoft YaHei UI',10),bg='white').pack(side='left')
    def submit():
        user,secret=(w.get().strip() for w in inputs)
        if not re.fullmatch(r'[a-zA-Z0-9]{12,64}',user) or not re.fullmatch(r'[a-zA-Z0-9_+/=-]{20,128}',secret):
            messagebox.showerror('请检查','请核对两项凭据是否完整。',parent=win);return
        try:save(user,secret,sign.get())
        except Exception:messagebox.showerror('保存失败','请确认使用原 Windows 账户且本机可用。',parent=win);return
        for w in inputs:w.delete(0,'end')
        try:
            if win.clipboard_get().strip() in (user,secret):win.clipboard_clear()
        except Exception:pass
        messagebox.showinfo('已保存在当前账户','配置已保存，还未实际发信。请刷新登录页，使用自己的手机号接收首条验证码。验证码只填写在网站里。',parent=win)
        win.destroy()
    tk.Button(area,text='保存并启用短信认证',bg='#1155ba',fg='white',relief='flat',command=submit,font=('Microsoft YaHei UI',11,'bold'),pady=9).pack(fill='x',pady=(12,3))
    label('保存时不发短信。单条按首档 0.06 元计，失败也占本机尝试次数。',9)
    win.mainloop()
if __name__=='__main__':setup()
