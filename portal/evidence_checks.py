"""Sector routing and reproducible checks on the applicant's own measurements."""
from __future__ import annotations
from decimal import Decimal as D
import re

# These are fixed search terms. Input text is never passed to a search engine.
ROUTES={
    'FLEX':('耐折阻隔膜','flexible packaging oxygen barrier film','阻隔膜','折曲',r'(?:柔性包装|耐折|折曲|耐揉搓).{0,14}阻隔膜|阻隔膜.{0,15}(?:耐折|折曲|揉搓)|flexible packaging barrier film'),
    'OPT':('光学贴合保护膜','optical protective film acrylic adhesive','光学保护膜','剥离力',r'(?:光学|贴合|偏光片).{0,15}(?:低残胶|低粘|丙烯酸|贴合).{0,8}保护膜|低残胶.{0,6}保护膜|optical protective film.{0,20}adhesive'),
    'ALK':('碱性电解槽隔膜','alkaline water electrolysis diaphragm','电解槽隔膜','碱性电解水',r'碱性.{0,9}电解.{0,10}(?:隔膜|隔板)|alkaline (?:water )?electrolys\w+.{0,16}(?:separator|diaphragm)'),
    'CER':('锂电陶瓷涂覆隔膜','ceramic coated lithium battery separator','涂覆隔膜','热收缩',r'(?:锂电|电池|陶瓷).{0,12}隔膜.{0,8}(?:陶瓷|涂层|涂覆)|陶瓷.{0,10}(?:锂电|电池|涂覆)隔膜|ceramic.{0,25}battery separator'),
    'JUICE':('果汁澄清超滤膜','fruit juice clarification ultrafiltration','超滤膜','果汁澄清',r'果汁.{0,14}超滤|超滤.{0,14}果汁|juice.{0,25}ultrafiltration'),
    'TEXTILE':('印染回用平板膜','textile wastewater flat sheet membrane','平板膜','印染废水',r'印染.{0,16}平板膜|平板膜.{0,16}印染|textile.{0,22}flat.sheet membrane'),
}

def focus(text):
    found=[k for k,v in ROUTES.items() if re.search(v[-1],text,re.I)]
    return found[0] if len(found)==1 else ''


def _fmt(number):
    return f'{number:,.2f}'.rstrip('0').rstrip('.')


def calculate(sector,pages):
    """Compute within-document deltas only. These are not independent verification."""
    rows=[]
    def check(page,title,value,details,quote):
        rows.append(dict(label=title,value=value,detail=details,source=page.get('id',''),page=page.get('page',1),quote=quote))
    def find(pattern):
        matches=[]
        for p in pages:
            for sentence in re.split(r'[。；\n]',p.get('text','')):
                text=re.sub(r'\s+','',sentence)
                m=re.search(pattern,text,re.I)
                if not m or re.search(r'文献|对标|他方|假设|竞品|预计|目标值|预测|举例|示例|参考值|同行|拟于|目标为|未测|未进行|尚未|计划于|将从|目标由',text[:m.end()]):continue
                matches.append((m.groups(),p,sentence.strip()[:260]))
        if len(set(g for g,p,q in matches))!=1:return None
        return matches[0]
    num=r'(?<![\d.])(\d{1,8}(?:\.\d+)?)(?![\d.])'
    unit=r'(?:L[/／]|LMH)'
    if sector in ('FLEX','ALK'):
        metric='透氧量' if sector=='FLEX' else '面积电阻'
        suffix=r'(?:cm[³3]|cc)[/／]' if sector=='FLEX' else r'(?:Ω|Ω|ohm)[·.⋅*]?cm(?:²|\^?2)'
        hit=find(metric+'(?:由|从)'+num+r'(?:升至|降至|增至|变为|下降到|增大到)'+num+suffix)
        if hit:
            (start,end),p,q=hit
            a,b=map(D,[start,end])
            if a:
                val=(b-a)/a*100
                check(p,metric+('上升' if val>0 else '下降' if val<0 else '持平'),_fmt(abs(val))+'%',
                      f'（{end} − {start}）÷ {start}。'+('折曲后透氧量越高，阻氧能力越弱。' if sector=='FLEX' else '单槽前后两点只能反映区间变化，不能外推寿命。'),q)
                check(p,'实测差额',_fmt(b-a)+(' cm³/(㎡·d)' if sector=='FLEX' else ' Ω·cm²'),f'末值 {end} 减初值 {start}。对照需使用相同测试方法。',q)
        if sector=='ALK':
            hit=find(r'(?:试用|送样)'+num+r'片')
            cost=find(r'(?:单片试制成本|每片成本)(?:估算|约|为)?'+num+'元')
            if hit and cost and hit[1] is cost[1]:
                qty,price,p,q=hit[0][0],cost[0][0],hit[1],hit[2]+'。'+cost[2]
                check(p,'计划试制支出',_fmt(D(qty)*D(price))+' 元',f'{qty} 片 × {price} 元/片。送样计划不计为收入。',q)
    if sector=='JUICE':
        hit=find('初始通量(?:为)?'+num+unit+r'.{0,25}首次清洗后(?:为)?'+num+unit+r'.{0,20}第二次(?:清洗后)?(?:为)?'+num+unit)
        if hit:
            (start,x,y),p,q=hit
            if D(start):
                for i,v in enumerate((x,y),1):
                    check(p,f'第 {i} 次清洗后通量保留率',_fmt(100*D(v)/D(start))+'%',f'{v} ÷ {start}。以初始清水通量为分母，不能替代果汁通量。',q)
    if sector in ('OPT','CER','TEXTILE'):
        prefix={'OPT':'剥离力','CER':'热收缩率(?:三批)?','TEXTILE':'平均通量'}[sector]
        suffix={'OPT':'gf/25mm','CER':'[%％]','TEXTILE':unit}[sector]
        hit=find(prefix+'(?:分别|依次)?(?:为)?'+num+r'[%％]?[、,，]'+num+r'[%％]?[、,，]'+num+suffix)
        if hit:
            values,p,q=hit
            a,b,c=map(D,values)
            if sector=='OPT':
                check(p,'卷内剥离力极差',_fmt(max(a,b,c)-min(a,b,c))+' gf/25 mm',f'三点最大值 {max(a,b,c)} 减最小值 {min(a,b,c)}。',q)
                if a:check(p,'卷尾相对卷首变化',_fmt((c/a-1)*100)+'%',f'（{c} − {a}）÷ {a}。剥离力未直接测量残胶。',q)
            elif sector=='CER':
                limit=re.search('(?:目标|限值)(?:为)?(?:不高于|≤)'+num+'[%％]',re.sub(r'\s+','',q))
                if limit:
                    threshold=D(limit[1])
                    bad=[f'第 {i} 批超出 {_fmt(v-threshold)} 个百分点' for i,v in enumerate([a,b,c],1) if v>threshold]
                    check(p,'逐批超出内控目标',str(len(bad))+' / 3 批',f'按 ≤ {_fmt(threshold)}% 逐批比较。'+'。'.join(bad),q)
                check(p,'三批平均热收缩率',_fmt((a+b+c)/3)+'%',f'（{a} + {b} + {c}）÷ 3。均值不能代替逐批判定。',q)
            elif a:
                check(p,'末周期相对首周期变化',_fmt((c/a-1)*100)+'%',f'（{c} − {a}）÷ {a}。范围仅限本轮旁路试验。',q)
                check(p,'三周期算术均值',_fmt((a+b+c)/3)+' L/(㎡·h)',f'（{a} + {b} + {c}）÷ 3。未按累计产水量加权。',q)
        if sector=='TEXTILE':
            hit=find(r'共'+num+r'元/立方米')
            base=find('对照'+num+r'元/立方米')
            annual=find('每年'+r'(\d{1,3}(?:,\d{3})+|\d+)立方米')
            if hit and base and annual and hit[1].get('id')==base[1].get('id')==annual[1].get('id'):
                cost,price,vol=hit[0][0],base[0][0],annual[0][0]
                change=(D(price)-D(cost))*D(vol.replace(',',''))
                check(hit[1],'年变动成本节省测算',_fmt(change)+' 元',f'（{price} − {cost}）元/m³ × {vol} m³。不含设备改造投入。',annual[2])
    if sector=='N':
        hit=find('通量(?:记录)?(?:为)?'+num+unit+r'.{0,18}截留率(?:为)?'+num+'[%％]')
        if hit:
            (flux,rejection),p,q=hit
            pressures=find(num+'MPa')
            pressure=pressures[0][0] if pressures and pressures[1] is p else None
            if pressure and D(pressure):
                check(p,'表观通量压比',_fmt(D(flux)/(D(pressure)*10))+' LMH/bar',f'{flux} ÷（{pressure} MPa × 10）。未扣渗透压，不代表纯水渗透系数。',q)
            if 0<=D(rejection)<=100:
                check(p,'按截留率折算透过比例',_fmt(100-D(rejection))+'%',f'100% − {rejection}%。须核对进、产水同批次浓度。',q)
    return rows

NEXT={
 'ALK':('区分单槽运行变化与离槽面电阻，先核对测试方法','按年度新增电解槽容量、单位容量隔膜面积和更换周期估计需求。送样片数不能充当订单。'),
 'CER':('先核对逐批热收缩，再看平均值','需要涂覆隔膜在锂电隔膜中的实际占比、可服务厚度范围和每平方米成交价。'),
 'FLEX':('先看折曲后的阻氧能力，再核对货架期','需将包装销量按膜层结构、克重和耐折等级拆分，再核对每平方米成交价。'),
 'JUICE':('核对连续清洗后的通量恢复与真实果汁工况','按果汁厂处理量、澄清工艺渗透率、设计通量和换膜周期估计用量。出口量不等于澄清膜需求。'),
 'OPT':('核对卷内剥离力波动，残胶需要另测','需要贴合线面积、保护膜使用次数与同等级成交价。功能膜大类收入不能代替低残胶细分市场。'),
 'TEXTILE':('先核对运行衰减与每吨回用水的成本边界','按印染回用水实际处理量、平板膜适配比例和设计通量折算装机面积，再计更换频次。'),
 'N':('对齐跨膜压差、回收率和盐浓度，再比较截留率','需先确定冲洗水回用线数、单线元件数、换膜周期和同规格单价。膜产品收入涵盖其他膜种。')
}
