"""Local-only operator window for a single approved enterprise lookup."""
import json
import threading
import tkinter as tk
from tkinter import ttk,messagebox
import webbrowser
import enterprise_check as check


def run():
    app=tk.Tk()
    app.title('膜研 · 企业登记核验')
    app.resizable(False,False)
    app.configure(background='#fff')
    app.option_add('*Font',('Microsoft YaHei UI',10))
    body=tk.Frame(app,bg='white',padx=28,pady=22)
    body.pack(fill='both',expand=True)
    def label(text,color='#233e5c',size=10,weight='normal',pad=4):
        line=tk.Label(body,text=text,fg=color,bg='white',anchor='w',justify='left',wraplength=495,
                      font=('Microsoft YaHei UI',size,weight))
        line.pack(fill='x',pady=(pad,3))
        return line
    label('膜研    /    企查查开放平台 · 735','#2d68a4',10,'bold')
    label('核验一家获授权企业','#132b46',17,'bold')
    label('密钥只保存在本机当前 Windows 账户中。只向企查查发送企业全称和接口认证信息，查询不会改变任何模拟团队的身份。')
    link=label('在企查查「账号安全」验证绑定手机，查看应用密钥 ↗','#085eac')
    link.configure(cursor='hand2')
    link.bind('<Button-1>',lambda event:webbrowser.open('https://openapi.qcc.com/manage/security/settings'))
    fields=[]
    for title,masked in [('获授权企业全称',False),('AppKey',True),('SecretKey',True)]:
        label(title,pad=11)
        field=ttk.Entry(body,width=55,show='●' if masked else '',font=('Microsoft YaHei UI',11))
        field.pack(fill='x',ipady=4)
        fields.append(field)
    try:
        peer=json.loads((check.directory()/'public-peer.json').read_text('utf8'))
        if check.real(peer['name']):
            fields[0].insert(0,peer['name'])
    except (KeyError,ValueError,TypeError,OSError):
        pass
    fields[0].focus_set()
    allow=tk.BooleanVar()
    tick=tk.Checkbutton(body,variable=allow,anchor='w',justify='left',bg='white',
        text='已获该企业查询授权，并确认 735 有可用试用次数。')
    tick.pack(fill='x',pady=(14,4))
    hint=label('本轮最多请求一次。失败、超时或重复点击均不自动重发。','#496781')
    def completed(result):
        if result=='ok':
            hint.config(text='核查成功。已加密保存登记摘要。项目登记全称和信用代码一致时，中心可读取回执。',fg='#116445')
        else:hint.config(text=check.MESSAGES.get(result,check.MESSAGES['failed']),fg='#a23925')
        submit.config(text='关闭',command=app.destroy,state='normal')
        app.protocol('WM_DELETE_WINDOW',app.destroy)
    def begin():
        if not allow.get():
            hint.config(text='请先确认企业授权与可用试用次数。',fg='#a23925')
            return
        company,key,secret=[x.get().strip() for x in fields]
        if not check.real(company):
            hint.config(text='请填写工商登记中的企业全称，课题组和模拟公司不适用。',fg='#a23925')
            return
        try:
            check.configure(company,key,secret)
        except (OSError,ValueError) as exc:
            hint.config(text=str(exc) if isinstance(exc,ValueError) else '无法保存，请检查本机权限。',fg='#a23925')
            return
        for f in fields:
            f.delete(0,'end')
            f.configure(state='disabled')
        submit.config(text='正在请求…',state='disabled')
        tick.config(state='disabled')
        app.protocol('WM_DELETE_WINDOW',lambda:None)
        hint.config(text='请勿关闭窗口。正在核对服务商回执。',fg='#2d68a4')
        def work():
            try:status=check.request_once(company)
            except Exception:status='locked'
            app.after(0,lambda:completed(status))
        threading.Thread(target=work).start()
    submit=tk.Button(body,text='保存并核查 1 次',command=begin,bg='#0b58a0',fg='white',borderwidth=0,
                     activebackground='#074682',activeforeground='white',cursor='hand2',pady=10)
    submit.pack(fill='x',pady=(12,4))
    if (check.directory()/check.CLAIM).exists():
        for f in fields:f.configure(state='disabled')
        tick.configure(state='disabled')
        completed('ok' if (check.directory()/check.SUMMARY).exists() else 'locked')
    app.update_idletasks()
    app.geometry('+%d+%d'%(max(0,(app.winfo_screenwidth()-app.winfo_width())//2),max(0,(app.winfo_screenheight()-app.winfo_height())//2)))
    app.lift()
    app.mainloop()


if __name__=='__main__':
    if not check.directory():raise SystemExit('Use the local center launcher')
    run()
