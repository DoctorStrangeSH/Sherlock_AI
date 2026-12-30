"""Optional browser regression. All messages and model responses are simulated."""
import sys
import os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from desktop_app import serve, Engine, Profile
from unittest.mock import patch
import time
e=Engine(Profile())
s=serve(e)
e.available=['qwen3:8b']
def run(text,*a,**kw):
 return dict(reply='Привет! О каком проекте речь?',items=[dict(kind='task',text='Отправить макет',due='2027-01-03'),dict(kind='memory',text='Удобнее звонить утром',due='')],tip='Уточни формат документа',handoff=False)
info=dict(user={'id':120},id='c1',is_enabled=True,rights={'can_reply':True})
def mock(method,**kw):
 return {'getMe':{'can_connect_to_business': True, 'username':'test_bot'},'getWebhookInfo':{},'getBusinessConnection':info,'sendMessage':{'message_id':123}}[method]
with sync_playwright() as pw, patch('telegram_pilot.Bot.call',side_effect=mock),patch('desktop_engine.analyze',side_effect=run),patch('telegram_pilot.analyze',side_effect=run):
 b=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
 p=b.new_page(viewport={"width":1280,"height":800})
 p.on('pageerror',lambda e: print(e))
 p.set_default_timeout(5000)
 p.goto('http://'+s.host+'/#'+s.secret)
 p.wait_for_selector('#input')
 p.fill('#input','Нужно отправить макет. Удобнее звонить утром.')
 p.keyboard.press('Enter')
 p.wait_for_selector('.answer')
 p.click('aside [data-a=pilot]')
 p.click('[data-a=demo]')
 p.click('[data-a=measure]')
 p.wait_for_selector('#traits .markers')
 p.select_option('#chooseVoice','')
 p.click('[data-a=preview]')
 p.wait_for_selector('#preview:text("О каком проекте")')
 assert 'Sherlock' not in p.inner_text('#preview')
 p.wait_for_selector('#previewTime:text("Генерация")')
 p.keyboard.press('Escape')
 p.fill('#token','12345678:'+'a'*35)
 p.click('[data-a=connect]')
 p.wait_for_selector('a:text("Подтвердить")')
 pilot=e.pilot
 with e.profile.lock:
    pilot.ingest(dict(message={'chat':{'id':120,'type':'private'},'from':{'id':120},'date':time.time(),'text':'/start '+pilot.pair}))
    pilot.ingest({'business_connection': info})
    e.profile.save()
 p.click('[data-a=enable]')
 p.click('[data-a=start]')
 p.wait_for_selector('[data-a=pause]')
 p.click('[data-a=diagnose]')
 p.wait_for_selector('#checks:has-text("Telegram · Готово"):has-text("Ollama · Готово")')
 p.keyboard.press('Escape')
 assert e.d['config']['auto']
 with e.profile.lock:
    pilot.since=0
    pilot.ingest(dict(business_message={'from':{'id':23},'chat':{'type':'private','first_name':'Саша','id':23},'date':time.time(),'text':'Привет','business_connection_id':'c1','message_id':123}))
    pilot.process(pilot.pending['23'],__import__('telegram_pilot').Bot(pilot.account['token']))
 p.click('aside [data-a=home]')
 p.wait_for_selector('.entry:has-text("Саша")')

 p.click('header [data-a=pause]')
 p.wait_for_selector('.switch:not(.play)')
 assert not e.d['config']['auto']
 p.click('aside [data-a=pilot]')
 p.click('[data-key=adapt]')
 p.wait_for_function('document.querySelector("[data-key=adapt]").checked')
 p.wait_for_timeout(300)
 with e.profile.lock:
    e.d["adapt_since"]=0
    for mid, text in enumerate(["приветик, ты как? :)", "ахаха, ну давай :)", "ты за? давай :)"], 200):
        pilot.ingest(dict(business_message={'from':{'id':120},'chat':{'type':'private','first_name':'Саша','id':23},'date':int(time.time()),'text':text,'business_connection_id':'c1','message_id':mid}))
    e.profile.save()
 p.click('[data-a^="try:"]')
 p.wait_for_selector('#traits .markers')
 p.keyboard.press('Escape')
 p.click('[data-a^="voice_toggle:"]')
 p.wait_for_selector('button:text("Возобновить")')
 p.click('[data-a=voice_clear]')
 p.click('[data-a^="yes-voice_clear"]')
 p.wait_for_selector('.voice',state='detached')
 assert not e.d["voices"] and not e.d["config"]["adapt"]
 p.click('aside [data-a=settings]')
 p.click('[data-a=openai]')
 p.fill('#apiKey','sk-'+'a'*35)
 p.click('[data-a=usecloud]')
 p.wait_for_selector('[data-a=local]')
 assert e.d['config']['provider']=='openai'
 assert 'sk-'+'a'*35 not in p.content()
 p.click('[data-a=local]')
 p.click('[data-a=uselocal]')
 p.wait_for_selector('[data-a=openai]')
 assert 'openai_key' not in e.d
 p.click('[data-key=capture]')
 p.wait_for_timeout(250)
 assert not e.d['config']['capture']
 for width,height in [(995,650),(720,555),(390,820)]:
    p.set_viewport_size(dict(width=width,height=height))
    for k in ('settings','log','pilot','chat','records','home'):
        p.click(f'aside [data-a={k}]')
        assert p.evaluate("document.querySelector('main').scrollWidth<=document.querySelector('main').clientWidth")
 b.close()
s.shutdown()
print("ok")
