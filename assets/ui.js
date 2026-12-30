
"use strict";
const $=s=>document.querySelector(s), view=$('#view'), modal=$('#modal');
const secret=location.hash.slice(1)||sessionStorage.getItem('access');
if(secret)sessionStorage.setItem('access',secret);
history.replaceState(null,'','/');
const paths={
 home:"M3 10 12 3 21 10V20Q21 21 20 21H15V14H9V21H4Q3 21 3 20Z",
 chat:"M4 20 5 16A9 8 0 1 1 9 19L4 20ZM8 10H16M8 13H13",
 records:"M5 4Q5 3 7 3H19V21H7Q5 21 5 19ZM5 17H19M9 8H15M9 11H13",
 pilot:"M21 3 3 11 10 14 13 21 21 3ZM10 14 16 8",
 log:"M3 11A9 9 0 1 1 5 18M3 5V11H9M12 7V12L16 14",
 settings:"M3 7H9M15 7H21M3 17H5M11 17H21M15 7A3 3 0 1 1 9 7 3 3 0 1 1 15 7M11 17A3 3 0 1 1 5 17 3 3 0 1 1 11 17",
 search:"M17 10A7 7 0 1 1 3 10 7 7 0 1 1 17 10M15 15 21 21",
 up:"M12 20V4M5 11 12 4 19 11", right:"M5 12H19M13 6 19 12 13 18",
 plus:"M12 4V20M4 12H20", check:"M5 12 10 17 19 7", close:"M6 6 18 18M18 6 6 18",
 spark:"M10 3Q10 12 2 13Q10 14 10 22Q11 14 19 13Q11 12 10 3ZM19 2V8M16 5H22",
 calendar:"M4 6H20V21H4ZM8 3V8M16 3V8M4 11H20M8 15H11",
 pause:"M8 5V19M16 5V19", exit:"M12 2V11M6 5A9 9 0 1 0 18 5",
 alert:"M12 4V14M12 19V20", memory:"M12 2 22 12 12 22 2 12ZM12 9V15M9 12H15",
 bin:"M4 6H20M6 6 7 21H17L18 6M9 6V3H15V6M10 10V17M14 10V17",
};
function icon(key){
 let p=paths[key]||paths.spark;
 if(key==="logo")p=Array.from({length:12},(_,i)=>`<ellipse cx="12" cy="6.8" rx="2.1" ry="5.6" transform="rotate(${i*30} 12 12)"/>`).join("");
 else p=`<path d="${p}"/>`;
 return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${key==="logo"?1.05:1.75}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
}
const titles={home:'Сегодня',chat:'Диалог',records:'Записи',pilot:'Автопилот',log:'Журнал',settings:'Настройки'};
const kinds={task:'Дело',note:'Заметка',memory:'Память'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const date=d=>new Date(d).toLocaleDateString('sv-SE');
const today=()=>date(new Date());
const fmt=d=>d===today()?'Сегодня':d===date(Date.now()+86400000)?'Завтра':new Date(d+'T12:00').toLocaleDateString("ru",{day:'numeric',month:'short',year:new Date().getFullYear()===Number(d.slice(0,4))?undefined:'numeric'});
const time=ts=>new Date(ts*1000).toLocaleTimeString("ru",{hour:"2-digit",minute:"2-digit"});
const sym=k=>`<div class="sym ${k}">${icon(({task:'calendar',note:'records',capture:'records',telegram:'pilot'})[k]||k)}</div>`;
const btn=(a,t,c='light',i='')=>`<button class="${c}" data-a="${a}">${i?icon(i):''}${t}</button>`;
const link=(a,t)=>btn(a,t+icon('right'),'click');
const close=btn('close','', 'ghost','close').replace('<button','<button aria-label="Закрыть"');
let state,page='home',filter="all",draft="",delay,stamp="",seq=0,applied=0,busy=false,closed=false;
function toast(text){
 const t=$('#toast');t.textContent=text;t.className="visible";clearTimeout(delay);delay=setTimeout(()=>t.className='',4800);
}
async function api(op,data={}){
 let id=++seq;
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Sherlock':secret},body:JSON.stringify({op,...data})});
 if(!res.ok)throw Error('Открой Sherlock заново через значок в трее.');
 const value=await res.json();
 if(value.error)throw Error(value.error);
 if(id>=applied&&op!=='exit'){applied=id;state=value;}
}
function bar(){
 const s=state;
 $('#side').innerHTML=`<div class="logo">${icon('logo')}<span>Sherlock</span></div>`+
 Object.keys(titles).map(k=>(k==='settings'?'<div class="grow"></div>':'')+`<button class="nav ${k===page?'active':''}" title="${titles[k]}" data-a="${k}">${icon(k)}<span>${titles[k]}</span></button>`).join('')+
 `<button class="nav exit" data-a="exit" title="Завершить работу">${icon("exit")}<span>Выйти</span></button>
 <div class="aside-state"><span class="dot ${s.selected?'on':''}"></span><div>${s.selected?'Локальная модель':'Без модели'}<br><small>${esc(s.selected||'Правила активны')}</small></div></div>`;
 $('#head').innerHTML=`<b>${titles[page]}</b><div class="actions">${btn('search','<span class="hide">Поиск</span> <kbd>Ctrl K</kbd>',"ghost","search")}
 <button title="${s.config.auto?'Выключить автоответы':'Настроить автопилот'}" data-a="${s.config.auto?'pause':'pilot'}" class="switch ${s.config.auto?'play':''}"><span class="dot ${s.config.auto?'on':''}"></span>${s.config.auto?'Автопилот включён'+icon("pause"):'Автопилот выключен'}</button></div>`;
}
function composer(home=false){
 return `<div class="composer ${home?'home-input':''}">
 <textarea id="input" aria-label="Сообщение" rows="1" maxlength="3000" placeholder="${home?'Что мне взять на себя?':'Напиши сообщение…'}">${esc(draft)}</textarea>
 <div class="row between">${btn('settings',esc(state.selected||'Подключить Ollama'),'ghost','spark')}
 <div class="row"><small class="hide">${state.busy?'Думаю…':'Enter для отправки'}</small><button aria-label="Отправить" class="go" data-a="submit" ${state.busy?'disabled':''}>${icon('up')}</button></div></div></div>`;
}
function entry(i){
 const meta=[i.due?`<span class="${i.due<today()&&!i.done?'gold':''}">${fmt(i.due)}</span>`:'',i.source?esc(i.source):''].filter(Boolean).join(" · ");
 return `<div class="entry ${i.done?'done':''}">${i.kind==='task'?`<button class="check" aria-label="Изменить статус" data-a="toggle:${i.id}">${i.done?icon('check'):''}</button>`:sym(i.kind)}
 <button class="grow hit" data-a="edit:${i.id}"><span class="text">${esc(i.text)}</span>${meta?`<br><small>${meta}</small>`:''}</button></div>`;
}
function eventHtml(i){
 return `<div class="entry">${sym(i.kind)}<div class="grow limited text">${esc(i.text)}</div><small>${date(i.ts*1000)===today()?time(i.ts):fmt(date(i.ts*1000))}</small></div>`;
}
function hint(k,title,text,action=""){
 return `<div class="hint">${sym(k)}<div class="limited"><h3>${title}</h3><p>${text}</p>${action}</div></div>`;
}
function home(){
 const hr=new Date().getHours(), greet=hr<5?'Доброй ночи':hr<12?'Доброе утро':hr<18?'Добрый день':'Добрый вечер';
 const tasks=state.items.filter(i=>i.kind==='task'&&!i.done).sort((a,b)=>(a.due||'z').localeCompare(b.due||'z'));
 const due=tasks.filter(i=>i.due&&i.due<=today());
 const title=new Date().toLocaleDateString('ru',{weekday:'long',day:'numeric',month:'long'}).replace(',','  · ');
 const feed=state.events.slice(0,4);
 return `<section class="hero"><div class="over">${title}</div><h1>${greet}</h1>
 <p>${due.length?'В фокусе сегодня — '+esc(due[0].text.slice(0,55))+(due[0].text.length>55?'…':''):tasks.length?'На сегодня срочных дел нет.':'Расскажи о планах. Я запомню важное.'}</p></section>
 ${composer(true)}<div class="columns"><section class="limited"><div class="section"><h2>Ближайшие дела${tasks.length?`<span class="number">${tasks.length}</span>`:''}</h2>${link('tasks','Все дела')}</div>
 ${tasks.length?tasks.slice(0,5).map(entry).join(''):hint('task','Пока свободно','Напиши, например, «Завтра нужно забрать заказ». Я добавлю дело с датой.',link("sample","Попробовать"))}</section>
 <section class="limited"><div class="section"><h2>Что сделал Sherlock</h2>${link('log','Журнал')}</div>
 ${feed.length?feed.map(eventHtml).join(''):hint('telegram','Помощник в Telegram','Могу отвечать в выбранных чатах и записывать просьбы.',link('pilot','Настроить'))}</section></div>`;
}
function chat(){
 const messages=state.chat.map(m=>m.role==='user'?`<div class="msg user">${esc(m.text)}</div>`:
 `<div class="answer">${sym('spark')}<div class="msg limited">${esc(m.text)}${m.added?.length?`<p class="mint">${m.added.map(x=>'✓  '+esc(x)).join('\n')}</p>${link('records','Открыть записи')}`:''}${m.tip?`<p>${esc(m.tip)}</p>`:''}</div></div>`);
 return `<section class="chat"><div class="row between"><small>Личный диалог · последние 80 сообщений</small>${btn('clear','Очистить','ghost','bin')}</div>
 <div class="thread">${messages.join('')||'<div class="blank"><h1>Чем помочь?</h1><p>Расскажи о планах своими словами. Я выделю дела, запомню предпочтения и предложу следующий шаг.</p></div>'}
 ${state.busy?'<div class="mint">Sherlock думает…</div>':''}</div>${composer()}</section>`;
}
function records(){
 const cats={all:'Все',task:'Дела',note:'Заметки',memory:'Память',done:'Готово'};
 const items=state.items.filter(i=>filter==='done'?i.done:!i.done&&(filter==='all'||i.kind===filter));
 if(filter==='task')items.sort((a,b)=>(a.due||'z').localeCompare(b.due||'z'));
 return `<section class="narrow stack"><div class="row between"><h1>Записи</h1>${btn("add","Добавить","primary","plus")}</div>
 <div class="chips">${Object.entries(cats).map(([k,t])=>btn('filter:'+k,t,filter===k?'selected':'')).join('')}</div>
 ${items.length?`<div class="panel">${items.map(entry).join('')}</div>`:hint('memory','Здесь пока пусто','Записи появятся из диалогов. Любую можно изменить или удалить.',link('chat','К диалогу'))}</section>`;
}
function log(){
 return `<section class="narrow stack"><div class="row between"><h1>Журнал</h1>${btn('clear_events','Очистить','ghost','bin')}</div>
 <p>Последние 120 действий и подсказок</p>${state.events.length?`<div class="panel">${state.events.map(eventHtml).join('')}</div>`:hint("spark","Действий пока нет","Здесь появятся ответы, подсказки и важные события.")}</section>`;
}
function toggle(k,title,sub){
 return `<div class="entry"><div class="grow"><h3>${title}</h3><p>${sub}</p></div><input aria-label="${title}" type="checkbox" data-key="${k}" ${state.config[k]?'checked':''}></div>`;
}

function markers(tags){
 return `<div class="markers">${tags.map(t=>`<span>${esc(t)}</span>`).join('')}</div>`;
}
function voices(){
 const active=state.config.adapt;
 const rows=state.voices.map(v=>{
  const ready=v.tags.length>0, using=active&&v.enabled;
  const desc=!v.enabled?'Общий стиль':!active?'Адаптация выключена':ready?'Стиль готов':`Собрано ${v.count} из 3`;
  return `<div class="voice">
    <div class="row wrap"><span class="avatar">${esc(Array.from(v.name)[0])}</span>
      <div class="grow limited"><h3>${esc(v.name)} ${v.handle?`<small>@${esc(v.handle)}</small>`:''}</h3>
      <small>${desc}${ready?' · реплик '+v.count:''}</small></div>
      ${ready&&using?btn('try:'+v.id,'Проверить','light','spark'):''}
      ${btn('voice_toggle:'+v.id,v.enabled?'Пауза стиля':'Возобновить','ghost')}
      <button class="ghost" title="Забыть стиль" aria-label="Забыть стиль" data-a="voice_forget:${v.id}">${icon('bin')}</button></div>
    ${markers(v.tags)}
   </div>`;
 }).join('');
 return `<div class="panel voices">
  <div class="row between"><div class="row">${sym('spark')}<h2>Мой стиль</h2></div>${link('demo','Пробный диалог')}</div>
  ${state.bot.paired?toggle('adapt','Перенимать мой стиль','Учитывать мои новые сообщения даже при выключенных автоответах. Для первого профиля нужны три подходящие реплики в одном разрешённом чате.'):'<p>Пишешь друзьям «приветик :)», а коллегам «Добрый день»? После привязки я смогу подбирать стиль отдельно в каждом чате.</p>'}
  ${rows?`<div class="voice-list">${rows}</div>`:''}
  ${state.bot.paired?`<div class="voice-foot"><small>Для стиля храню признаки до 40 твоих реплик на чат за 90 дней. Сообщения собеседников и ботов пропускаю. Пауза стиля оставляет общий тон ответов.</small>${rows?btn('voice_clear','Забыть все стили','ghost'):''}</div>`:''}
  </div>`;
}
const cloud=()=>state.config.provider==='openai';
const telegramModel=()=>cloud()?'OpenAI · '+state.apiModel:'Ollama · '+(state.selected||'нет модели');
function openPreview(id,tryOwn){
 const choices=[['','Общий стиль'],['demo','Мои примеры']];
 if(state.config.adapt)for(const v of state.voices){
  if(v.enabled&&v.tags.length) choices.push([v.id,v.name+(v.handle?' @'+v.handle:'')]);
 }
 show('Пробный диалог',`<label>Входящее сообщение<textarea id="example" class="field" rows="2" maxlength="1600">Привет! Как насчёт встречи завтра?</textarea></label>
  <label>Стиль ответа<select id="chooseVoice">${options(choices,tryOwn?'demo':id||'')}</select></label>
  <div id="demoInput" class="stack" hidden><label>Твои реплики · по одной на строку<textarea id="examples" class="field" rows="3" maxlength="3000">приветик, ты как? :)
ахаха, ну давай :)
а ты как думаешь? давай обсудим :)</textarea></label>
  ${btn('measure','Определить стиль','light','spark')}</div>
  <div id="traits"></div><p>${esc(telegramModel())}. ${cloud()?'Тестовый текст и признаки стиля уйдут в OpenAI. Используй выдуманные примеры.':'Проба проходит на этом ПК.'} Сообщения в Telegram не отправляются.</p>
  ${btn('preview','Показать ответ','primary')}<div id="preview"></div><small id="previewTime"></small>`);
 const select=$('#chooseVoice');
 function reset(){
  const v=state.voices.find(x=>x.id===select.value);
  $('#demoInput').hidden=select.value!=='demo';
  $('#traits').innerHTML=v?markers(v.tags):'';
  $('#preview').textContent='';$('#previewTime').textContent='';
 }
 select.onchange=reset;$('#examples').oninput=reset;
 $('#example').oninput=()=>{ $('#preview').textContent='';$('#previewTime').textContent=''; };$('#previewTime').textContent='';
 reset();
}

function pilot(){
 const b=state.bot, on=state.config.auto;
 return `<section class="narrow stack"><div><h1>Автопилот</h1><p>Отвечаю на новые сообщения в выбранных личных чатах, даже когда ты пишешь сам. Пишу без подписи в стиле этого чата.</p></div>
 ${!cloud()&&!state.selected?hint('alert','Выбери модель для Telegram','Запусти Ollama или подключи OpenAI в настройках.',link('settings','Выбрать модель')):`<div class="row between wrap"><small>${esc(telegramModel())}</small>${link('settings','Сменить модель')}</div>`}
 ${!b.name?`<div class="panel stack"><div class="row">${sym('telegram')}<h2>Подключи отдельного бота</h2></div>
 <p>1. Открой <a href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a>, создай бота через /newbot и включи для него Secretary Mode.</p>
 <p>2. Вставь токен ниже. Код входа, номер телефона и файл .env не нужны.</p>
 <label>Токен бота<input id="token" autocomplete="off" type="password" placeholder="Из BotFather"></label>
 <div>${btn("connect","Подключить","primary","pilot")}</div></div>`:
 `<div class="panel stack"><div class="row wrap">${sym('telegram')}<div class="grow"><h2>@${esc(b.name)}</h2><p>${esc(b.status)}${b.working?' · Готовлю ответ':''}</p></div>${btn('disconnect','Отключить','ghost')}</div>
 ${!b.paired?`<p>Подтверди свой аккаунт. Открой бота с этого компьютера и нажми «Запустить». Ссылка личная, не пересылай её.</p>
 <div><a class="primary" rel="noopener noreferrer" target="_blank" href="https://t.me/${encodeURIComponent(b.name)}?start=${encodeURIComponent(b.pair)}">Подтвердить в Telegram ↗</a></div>`:
 `<p>В Telegram открой Настройки → Автоматизация чатов (Chat Automation). Выбери @${esc(b.name)}, разреши ответы и отметь нужные чаты. Для пробы выбери один чат.</p>
 <div class="row"><span class="dot ${b.linked?'on':''}"></span>${b.linked?'Доступ к ответам подтверждён':'Жду подключения или нового сообщения'}</div>
 <div class="row wrap">${btn('diagnose','Проверить без отправки','light','search')}${btn(on?'pause':'enable',on?'Выключить автоответы':'Включить автоответы',on?'light':'primary',on?'pause':'spark')}</div>`}</div>`}
 ${voices()}

 <div class="panel"><h2>Как я работаю</h2>
 <div class="entry">${sym('chat')}<div><h3>Отвечаю без согласования</h3><p>Если ты уже ответил, не дублирую твою реплику. На следующее входящее отвечаю сразу. Если нужно твоё решение или модель недоступна, отправляю короткое уведомление и отмечаю чат в журнале.</p></div></div>
 <div class="entry">${sym('memory')}<div><h3>Разделяю разговоры</h3><p>Контекст каждого чата храню в памяти процесса. Полезные факты и просьбы попадают в «Записи», отправленные ответы — в журнал. Это можно отключить для записей в настройках.</p></div></div>
 <div class="entry">${sym('spark')}<div><h3>Работаю в фоне</h3><p>На Windows закрытие окна оставляет Sherlock в трее. Для работы нужны включённый ПК и интернет. Для диалога нужна доступная модель. После запуска восстанавливаю выбранный режим.</p></div></div></div></section>`;
}
function options(pairs,active){
 return pairs.map(([v,t])=>`<option value="${esc(v)}" ${v===active?'selected':''}>${esc(t)}</option>`).join('');
}
function settings(){
 const list=state.models.slice();
 if(state.config.model&&!list.includes(state.config.model))list.push(state.config.model);
 return `<section class="narrow stack"><h1>Настройки</h1>
 <div class="panel stack">
 <div class="row wrap">${sym('telegram')}<div class="grow"><h2>Ответы в Telegram</h2><p class="mint">${esc(telegramModel())}</p></div>
 ${cloud()?btn('local','Вернуться к Ollama','light'):btn('openai','Подключить OpenAI','light','spark')}</div>
 <p>${cloud()?'Входящее сообщение, недавние реплики чата и признаки стиля отправляются в OpenAI. Личный диалог с Sherlock остаётся на ПК.':'Сейчас ответы генерируются на ПК. OpenAI можно подключить отдельно для Telegram.'}</p>
 <label>Общий стиль для чатов без адаптации<select data-key="tone">${options([['warm','Тёплый'],['short','Краткий'],['formal','Деловой']],state.config.tone)}</select></label></div>
 <div class="panel stack"><div class="row between"><h2>Локальный ИИ</h2>${btn('scan',state.scanning?'Ищу…':'Обновить','ghost','search')}</div>
 <label>Модель Ollama<select data-key="model">${options([['','Авто'],...list.map(m=>[m,m])],state.config.model)}</select></label>
 ${state.selected?`<p class="mint">Выбрана ${esc(state.selected)}</p>`:'<p>Запусти <a href="https://ollama.com/download" target="_blank" rel="noopener noreferrer">Ollama</a>. Если моделей ещё нет, в PowerShell выполни <code>ollama pull qwen3:8b</code> и нажми «Обновить».</p>'}
 <small>Для личного диалога с Sherlock${cloud()?'':' и ответов в Telegram'}.</small></div>
 <div class="panel">${toggle('capture','Записывать автоматически','Дела, заметки и факты из новых разговоров.')}${toggle('tips','Подсказывать','Предложения по ходу разговора и ежедневная сводка дел в трее.')}</div>
 <div class="panel"><h3>Личные данные</h3><p>${state.stored?'Профиль защищён Windows DPAPI. Записи хранятся до удаления. Последние 80 сообщений личного диалога и 120 событий можно очистить отдельно.':'Тестовый сеанс без записи на диск.'}</p><p>Личный диалог работает через Ollama на этом ПК. Для ответов используются только данные текущего чата.</p></div>
 <div>${btn('exit','Завершить работу','light','exit')}</div></section>`;
}
function render(force=false){
 const newStamp=JSON.stringify([state.rev,state.busy,state.models,state.selected,state.bot,state.scanning,today()]);
 if(!force&&stamp===newStamp)return;
 const focus=document.activeElement?.id;
 if(!force&&(['token'].includes(focus)||$('#token')?.value||modal.open))return;
 stamp=newStamp;
 const old=$('#input'),start=old?.selectionStart,end=old?.selectionEnd;
 bar();
 view.innerHTML=({home,chat,records,log,pilot,settings})[page]();
 if($('#input')){
  resize();
  if(focus==='input'||(force&&page==="chat")){
   $('#input').focus({preventScroll:true});
   if(start!=null)$('#input').setSelectionRange(start,end);
  }
 }
 if(page==='chat'&&(force||$('main').scrollHeight-$('main').scrollTop-$('main').clientHeight<500))$('main').scrollTop=$('main').scrollHeight;
}
function navigate(name){
 page=name;
 if(page==='records')filter='all';
 $('main').scrollTop=0;render(true);
}
function show(title,html){
 modal.innerHTML=`<div class="stack"><div class="row between"><h2>${title}</h2>${close}</div>${html}<p class="gold" id="err"></p></div>`;
 modal.showModal();
}
function edit(id){
 const i=state.items.find(i=>i.id===id)||{kind:kinds[filter]?filter:"task"};
 show(id?'Изменить запись':'Новая запись',`<label>Тип<select id="kind">${options(Object.entries(kinds),i.kind)}</select></label>
 <label>Текст<textarea autofocus class="field" rows="4" maxlength="500" id="content">${esc(i.text)}</textarea></label>
 <label id="dueLabel" ${i.kind==='task'?'':'hidden'}>Срок<input type="date" id="due" value="${esc(i.due)}"></label>
 <div class="row between">${id?btn('delete:'+id,"Удалить","danger","bin"):""}${btn('save:'+(id||''),"Сохранить","primary")}</div>`);
 $('#kind').onchange=()=>$('#dueLabel').hidden=$('#kind').value!=='task';
 $('#content').focus();
}
function search(){
 show("Поиск",'<input type="search" id="q" placeholder="Дела, заметки, память и диалог"><div id="results"></div>');
 const q=$('#q');
 function run(){
  const target=q.value.trim().toLowerCase();
  const matches=[...state.items.map(i=>['edit:'+i.id,kinds[i.kind],i.text]),...state.chat.map(m=>['chat','Диалог',m.text]).reverse()];
  $('#results').innerHTML=matches.filter(m=>m[2].toLowerCase().includes(target)).slice(0,40).map(([a,k,t])=>btn(a,`<small>${k}</small>${esc(t.slice(0,140))}`,'hit')).join('')||'<p>Ничего не найдено</p>';
 }
 q.oninput=run;q.focus();run();
}
function resize(){const t=$('#input');t.rows=Math.max(1,Math.min(5,t.value.split(/\n/).reduce((a,l)=>a+Math.max(1,Math.ceil(l.length/Math.max(19,t.clientWidth/9))),0)));}
async function act(action){
 if(busy||!state)return;
 const [op,id]=action.split(':');
 if(op==='close'){modal.close();return;}
 if(titles[op]){modal.close();navigate(op);return;}
 if(op==='search'){search();return;}
 if(op==='add'||op==='edit'){edit(id);return;}
 if(op==='tasks'||op==='filter'){filter=id||'task';page='records';render(true);return;}
 if(op==='sample'){draft="Завтра нужно забрать заказ";$('#input').value=draft;$('#input').focus();resize();return;}

 if(op==='try'||op==='demo'){openPreview(id,op==='demo');return;}
 if(op==='openai'){
  show('OpenAI для Telegram',`<p>${esc(state.apiModel)} · API оплачивается отдельно. Для проверки отправлю выдуманное приветствие. При успехе переключу автоответы и пробный диалог на OpenAI.</p>
   <label>Ключ OpenAI API<input id="apiKey" type="password" maxlength="503" autocomplete="off" spellcheck="false" placeholder="sk-…"></label>
   <small><a href="https://platform.openai.com/api-keys" target="_blank" rel="noopener noreferrer">Создать ключ ↗</a> · ${state.stored?'Хранится в защищённом профиле Windows.':'Только на время сеанса.'}</small>
   <p>В OpenAI будут отправляться новые сообщения из всех разрешённых чатов, до шести предыдущих реплик этого чата, в том числе твоих, и признаки стиля. Пробные сообщения тоже. Записи и личный диалог Sherlock останутся на ПК.</p>
   ${btn('usecloud','Проверить и включить','primary')}`);
  return;
 }
 if(op==='local'){
  show('Вернуться к Ollama?',`<p>Удалю API-ключ из профиля и сброшу временный контекст. ${state.selected?'Для Telegram выбрана '+esc(state.selected)+'.':'Запусти Ollama для содержательных ответов.'} Уже начатый запрос отменить нельзя.</p>${btn('uselocal','Удалить ключ и переключить','primary')}`);
  return;
 }
 if(op==='diagnose'){
  show('Проверка автопилота','<p>Проверю права бота и ответ на выдуманное приветствие. Проверка не отправляет сообщения и не меняет режим автопилота.</p><div class="stack" id="checks" role="status">Проверяю Telegram и модель…</div><small>Доступ к конкретному чату и доставку можно проверить только при реальном ответе.</small>');
  const dest=$('#checks');
  try{
   const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Sherlock':secret},body:JSON.stringify({op})});
   const out=await r.json();
   if(!dest.isConnected)return;
   if(out.error)dest.textContent=out.error;
   else dest.innerHTML=out.checks.map(c=>`<div><h3 class="${c.ok?'mint':'gold'}">${esc(c.label)} · ${c.ok?'Готово':'Проверь'}</h3><p>${esc(c.detail)}</p></div>`).join('');
  }catch{dest.textContent='Не удалось связаться с Sherlock.';}
  return;
 }
 if(op==='preview'||op==='measure'){
  const dest=$(op==='preview'?'#preview':'#traits'),send=$(`[data-a=${op}]`),select=$('#chooseVoice');
  const voice=select.value,examples=voice==='demo'?$('#examples').value:'',text=$('#example').value;
  send.disabled=true;dest.textContent=op==='preview'?'Готовлю пример…':'Смотрю на стиль…';
  try{
   const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Sherlock':secret},
    body:JSON.stringify({op:op==='measure'?'style_demo':'preview',text,voice:voice==='demo'?'':voice,examples})});
   const out=await r.json();
   if(!dest.isConnected||select.value!==voice||$('#example').value!==text||(voice==='demo'&&$('#examples').value!==examples))return;
   if(out.tags)dest.innerHTML=out.tags.length?markers(out.tags):'Нужны три подходящие реплики с новой строки.';
   else{
    dest.textContent=out.error||out.preview;
    if(op==='preview')$('#previewTime').textContent=out.elapsed!=null?'Генерация · '+out.elapsed+' с':'';
   }
  }catch{dest.textContent="Проверь связь с приложением.";}
  finally{send.disabled=false;}
  return;
 }
 if(op==='voice_forget'||op==='voice_clear'){
  const one=op==='voice_forget';
  show(one?'Забыть стиль этого чата?':'Забыть все стили?',`<p>${one?'Если адаптация включена, новые реплики сформируют стиль заново.':'Адаптация выключится. Все накопленные признаки будут удалены.'} Записи и журнал сохранятся.</p>`+btn('yes-'+op+':'+(id||''),'Забыть','danger'));return;
 }

 if(op==='enable'){
  show("Включить автопилот?",(cloud()?'<p class="gold">Текст и контекст разрешённых чатов будут отправляться в OpenAI.</p>':'')+'<p>Я буду отвечать без подтверждения во всех чатах, которые ты разрешил этому боту в Telegram. Если вопрос требует твоего участия или модель недоступна, отправлю короткое уведомление. Ответы ИИ могут содержать ошибки.</p>'+btn('start','Включить','primary'));return;
 }
 if(['clear','clear_events','disconnect','delete'].includes(op)){
  const title=({clear:'Очистить диалог?',clear_events:'Очистить журнал?',disconnect:'Отключить бота и удалить токен и стили с ПК?',delete:'Удалить запись?'})[op];
  show(title,btn('yes-'+op+':'+(id||''),'Подтвердить','danger'));return;
 }
 busy=true;
 try{
  if(op==='submit'){
   if(!draft.trim()||state.busy)return;
   await api('chat',{text:draft});draft='';navigate('chat');
  }else if(op==='save'){
   await api(id?'edit':'add',{id,kind:$('#kind').value,text:$('#content').value,due:$('#due').value});modal.close();
  }else if(op==='start'||op==='pause'){
   await api('config',{key:'auto',value:op==='start'});modal.close();
  }else if(op==='usecloud'||op==='uselocal'){
   const key=$('#apiKey')?.value.trim()||'';
   if($('#apiKey'))$('#apiKey').value='';
   $('#err').textContent=op==='usecloud'?'Проверяю ключ и модель…':'Переключаю…';
   await api('provider',{provider:op==='usecloud'?'openai':'ollama',key});
   modal.close();toast(cloud()?'OpenAI подключён для Telegram':'Ключ удалён. Выбрана Ollama');
  }else if(op==='connect'){
   toast("Проверяю подключение…");await api(op,{token:$('#token').value});toast('Бот подключён');
  }else if(op==='exit'){
   await api(op);closed=true;document.body.innerHTML='<div class="blank">Sherlock остановлен. Окно можно закрыть.</div>';window.close();return;
  }else{
   await api(op.replace('yes-',''),{id});modal.close();
  }
  render(true);
 }catch(e){if(modal.open)$('#err').textContent=e.message;else toast(e.message);}
 finally{busy=false;}
}
document.addEventListener('click',e=>{const el=e.target.closest('[data-a]');if(el)act(el.dataset.a);});
document.addEventListener('input',e=>{if(e.target.id==='input'){draft=e.target.value;resize();}});
document.addEventListener('change',async e=>{
 const el=e.target;if(!el.dataset.key)return;
 try{await api('config',{key:el.dataset.key,value:el.type==='checkbox'?el.checked:el.value});}catch(err){toast(err.message);}
 render(true);
});
document.addEventListener('keydown',e=>{
 if(e.ctrlKey&&e.code==='KeyK'){e.preventDefault();act("search");}
 else if(e.key==='Enter'&&e.target.id==="input"&&!e.shiftKey&&!e.isComposing){e.preventDefault();act('submit');}
});
async function poll(){
 if(closed)return;
 try{if(!busy){await api('state');if(!busy)render();}}
 catch(e){toast("Нет связи с приложением. Открой Sherlock из трея.");}
 setTimeout(poll,document.hidden?6000:1300);
}
poll();
