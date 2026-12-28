"""AlgaDoc jury handout. Requires Python 3.11+, reportlab, fontTools, brotli and qrcode."""
import io,json
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from fontTools.ttLib import TTFont as Font
from fontTools.varLib.instancer import instantiateVariableFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
import qrcode

BASE=Path(__file__).resolve().parents[2]
APP=BASE/'design/globe'
OUT=BASE/'output/pdf'
OUT.mkdir(exist_ok=True,parents=True)
SITE='https://algadoc.vercel.app/'
PLAN=SITE+'AlgaDoc-operator.html'
DEMO=PLAN+'#sensorReplay'
read=lambda name:json.loads((APP/'assets'/('AlgaDoc-'+name+'.json')).read_bytes())
schedule=read('schedule')
intake=read('intake')['timing']
sample=intake['sites'][intake['primary']]
case=schedule['cases']['1']['7']
stamp,request,routine,irrigation=next(r for r in case['pairs'] if r[0][:10]=='2025-06-13')
t=datetime.fromisoformat(stamp).astimezone(ZoneInfo(sample['timezone']))
assert [str((t+timedelta(minutes=x)).time()) for x in (0,request,routine,irrigation[8])]==['03:00:00','05:00:00','07:00:00','08:00:00']
assert case['at_120_minutes'][8]==[0,6,0,2] and case['at_120_minutes'][14]==[8,0,0,0]
assert max(row[1]-row[2] for row in case['at_120_minutes'])==6
assert [sample[k] for k in ('requests','confirmed','false_requests')]==[42,27,15]
assert [sample['lag_1'][k]['median_minutes']for k in ('daily','four')]==[120,0]
assert [sample['lag_1']['daily'][k]for k in ('pairs','returned_below','unknown')]==[8,15,4]
assert sample['lag_1']['four']['pairs']==24
water=read('irrigation')
reports=[row for s in water['reservoirs']for row in s['samples']]
gaps=sorted((datetime.fromisoformat(r['reported_date'])-datetime.fromisoformat(r['date'])).days for r in reports if r['reported_date'])
assert (len(water['reservoirs']),len(reports),len(gaps),gaps[45:47])==(13,93,92,[8,8])
for name,key,weight in [('News','newsreader',500),('DM','dmsans',400),('Bold','dmsans',650),('Mono','ibmplexmono',400)]:
    font=Font(APP/'fonts'/(key+'.woff2'),recalcTimestamp=False)
    if 'fvar' in font:font=instantiateVariableFont(font,{'wght':weight})
    font.flavor=None
    f=io.BytesIO()
    font.save(f)
    f.seek(0)
    pdfmetrics.registerFont(TTFont(name,f))

W,H=A4
c=canvas.Canvas(str(OUT/'AlgaDoc-brief.pdf'),pagesize=A4,invariant=1)
c.setTitle('AlgaDoc | Before irrigation')
c.setAuthor('AlgaDoc')
ink='#113c31'
paper='#f5f2e9'
dark='#173930'
dim='#39594f'
amber='#ffc481'
rust='#963d14'
light='#cce5d7'
rule='#b4c2b8'
def box(x,y,w,h,color):
    c.setFillColor(HexColor(color));c.rect(x,H-y-h,w,h,stroke=0,fill=1)
def line(x,y,x2,y2,color=rule,width=.5):
    c.setLineWidth(width);c.setStrokeColor(HexColor(color));c.line(x,H-y,x2,H-y2)
def text(x,y,s,font='DM',size=11,color=ink,space=0,width=None,align='left',link=None):
    w=pdfmetrics.stringWidth(s,font,size)+space*(len(s)-1)
    if width is not None:assert w<=width,(s,w,width)
    if align=='right':x-=w
    if align=='center':x-=w/2
    assert x>=0 and x+w<=W and 0<y<H,(x,y,s,w)
    ob=c.beginText(x,H-y);ob.setFont(font,size);ob.setFillColor(HexColor(color))
    ob.setCharSpace(space);ob.textOut(s);ob.setCharSpace(0);c.drawText(ob)
    if link:
        line(x,y+2,x+w,y+2,color,.35)
        c.linkURL(link,(x,H-y-4,x+w,H-y+size),relative=0)
def lines(x,y,words,width,leading=15,**style):
    for n,row in enumerate(words):text(x,y+n*leading,row,width=width,**style)
def code(x,y,s):text(x,y,s,'Mono',8.5,dim,.6)
def qr(x,y,w):
    q=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,border=4)
    q.add_data(DEMO);q.make(fit=True)
    a=q.get_matrix();u=w/len(a)
    box(x,y,w,w,'#ffffff')
    for j,row in enumerate(a):
        for i,v in enumerate(row):
            if v:box(x+i*u,y+j*u,u+.035,u+.035,ink)
    c.linkURL(DEMO,(x,H-y-w,x+w,H-y),relative=0)

box(0,0,W,H,paper)
text(36,51,'AlgaDoc','News',34,ink,-.056*34)
text(559,46,'WATER  2.4    /    BGU CLIMATE HACKATHON    /    28 DEC 2026','Mono',8.2,dim,.3,align='right')
line(36,67,559,67)
text(36,116,'Can the crew finish a water check','News',36,ink,-1.05,width=526)
text(36,155,'before irrigation starts?','News',36,ink,-1.05,width=526)
lines(36,182,['AlgaDoc shows operators of treated-effluent reservoirs how much time they have to sample',
 'the intake, review the result and check the filter before the next irrigation cycle.'],526,15.5,size=11.4)
code(36,228,'01   /   NORTHERN ISRAEL')
text(36,251,'8 days','News',22)
lines(36,269,['Median time from sampling to report date in 92',
 'of 93 reports from 13 Maagrey Asher reservoirs.',
 'Actual delivery times were unavailable.'],251,13.5,size=10.2)
code(308,228,'02   /   GLOBAL MONITORING')
text(308,251,'Why local checks matter','News',20.5)
lines(308,269,['In a 2023-24 El Niño comparison, the one-day',
 'model caught 322 of 1,378 chlorophyll rises.',
 'Keep routine checks in place.'],251,13.5,size=10.2)

box(36,318,523,202,ink)
text(52,341,'03   /   LAKE MAUMELLE, USA    /    13 JUN 2025    /    LOCAL TIME','Mono',8.4,light,.3)
text(52,368,'One sensor event, two check schedules','News',22,paper,-.4)
lines(52,385,['The first high reading was at 03:00. A second high reading and an assumed one-hour delay',
 'put the request at 05:00. Both crews need two hours. The 08:00 irrigation start is hypothetical.'],489,13,size=10.1,color=paper)
x=lambda h:172+65.5*(h-4)
for h in range(4,10):
    text(x(h),424,f'{h:02d}:00','Mono',8.9,amber if h==8 else light,align='center')
    line(x(h),430,x(h),494,'#4d6d63')
for y,h,label in [(439,5,'With request'),(470,7,'Daily review')]:
    text(52,y+12,label,'Bold',10.4,paper)
    box(x(h),y,x(h+2)-x(h),16,light if h==5 else amber)
    text(x(h+1),y+11.4,'Check intake','Bold',9.4,ink,align='center')
line(x(8),429,x(8),496,amber,1.5)
text(x(8),508,'Irrigation starts','Bold',9,amber,align='center')
text(52,508,'Simulated shift on a US raw water intake','DM',9.1,light)

code(36,546,'04   /   REPLAY ON EIGHT COMPARABLE EVENTS')
text(36,579,'6 of 8','News',26,ink,-.7)
text(221,579,'0 of 8','News',26,ink,-.7)
text(400,579,'8 of 8','News',26,ink,-.7)
text(36,595,'By 08:00 with a request','DM',9.9,width=177)
text(221,595,'By 08:00 with daily review','DM',9.9,width=176)
text(400,595,'By 14:00 with either method','DM',9.9,width=158)
lines(36,619,['08:00 gave the largest advantage among 24 start times. The median gain was two hours for a',
 '07:00 daily review. With four reviews per day, the median was zero across 24 comparable events.'],522,14,size=10.5)
lines(36,655,['Of 42 requests, 15 were false. Of the 27 sustained signals, 15 faded before daily review and four',
 'lacked follow-up. The comparison measures detection of a sensor change after it began.'],522,14,size=10.5,color=dim)
line(36,685,559,685)
qr(36,699,87)
text(139,715,'Test a sensor on your own schedule','News',19,ink,-.45,width=416)
lines(139,732,['Scan to run the USGS example or use a local file. In a pilot, log notice time,',
 'completed checks and missed irrigation. Track high chlorophyll, confirmed',
 'blooms, toxins and filter blockages separately.'],414,13.5,size=10.4)
text(139,780,'Run the replay','Bold',10,ink,link=DEMO)
text(241,780,'Try Afek','Bold',10,ink,link=PLAN+'?site=afek')
text(314,780,'Open the atlas','Bold',10,ink,link=SITE+'#outlook')
text(559,780,'algadoc.vercel.app','Mono',8.8,ink,align='right')
line(36,796,559,796)
text(36,815,'Sources','Bold',8.6)
text(83,815,'Maagrey Asher reports','DM',8.6,dim,link=water['source_url'])
text(194,815,'USGS 072632996','DM',8.6,dim,link=sample['url'])
text(286,815,'Climate comparison','DM',8.6,dim,link=PLAN+'#enso')
text(558,815,'AI tools · ChatGPT and Codex','DM',8.6,dim,align='right')
c.showPage()
c.save()
