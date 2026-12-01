"""Mobile account tabs and native modal sheets; no financial calculations."""
CSS = '''
.setup-step{font-size:16px;margin:20px 0 10px;color:#203932}
.money-entry{display:flex;align-items:center;gap:8px;background:#fff;border:1px solid #c9d5cc;border-radius:12px;padding:0 12px;margin-top:8px}.money-entry:focus-within{border-color:#225342;box-shadow:0 0 0 2px #22534218}.money-entry input{flex:1;min-width:0;width:100%;border:0;border-radius:0;background:transparent;padding:13px 0;margin:0;box-shadow:none;outline:none;font-size:18px;font-variant-numeric:tabular-nums}.money-mark,.money-unit{flex:none;color:#486457;font-size:14px}
main{padding-top:24px;padding-bottom:96px}h1{font-size:28px;margin:10px 0}.intro{margin-bottom:10px}.tabs{margin-bottom:20px}.page-nav{margin-bottom:16px}.balance{margin-bottom:12px;font-size:30px}.money-note{margin-bottom:0}.mobile-actions{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:18px 0}.mobile-actions button{background:#225342;color:#fff;border:0;border-radius:12px;padding:13px;font-weight:600}.simple-more{font-size:13px;color:#486457;margin:4px 0 12px}.simple-more>summary{font-weight:400}.more-actions{display:flex;gap:12px;flex-wrap:wrap;padding:6px 0}.more-actions button{border:0;background:none;padding:8px 0;color:#486457;text-decoration:underline;text-underline-offset:4px;font-size:13px}.metrics{gap:18px;flex-wrap:wrap}.account-tabs{position:fixed;bottom:0;left:50%;transform:translateX(-50%);width:min(100%,560px);background:#fafbf7f5;backdrop-filter:blur(12px);border-top:1px solid #ccd5cc;display:grid;grid-template-columns:1fr 1fr;padding:8px 16px max(8px,env(safe-area-inset-bottom));z-index:10}.account-tabs button{border:0;background:none;color:#6b7b72;min-height:48px;font-size:15px;border-radius:10px}.account-tabs button[aria-selected=true]{background:#e6eee7;color:#225342;font-weight:650}[hidden]{display:none!important}.sheet{position:fixed;inset:auto 0 0;margin:0 auto;width:100%;max-width:560px;max-height:92vh;max-height:92dvh;background:#fff;color:#203932;border:0;border-radius:22px 22px 0 0;padding:0;overflow:auto;overscroll-behavior:contain;box-shadow:0 12px 60px #14281e33}.sheet::backdrop{background:#14281e66}.sheet-head{position:sticky;top:0;z-index:2;background:#fff;display:flex;align-items:center;justify-content:space-between;padding:14px 20px;border-bottom:1px solid #e2e7e1}.sheet-head h2{font-size:19px;margin:0}.sheet-close{border:0;background:#f0f3ed;color:#304d40;border-radius:50%;font-size:24px;line-height:1;width:40px;height:40px;flex:0 0 40px}.sheet-body{padding:20px 20px max(24px,env(safe-area-inset-bottom))}.sheet .primary{position:sticky;bottom:0;box-shadow:0 -8px 16px #ffffffd9}.sheet .secondary{background:none;border:0;width:100%;color:#486457;padding:8px}.sheet .status{margin-bottom:20px}.modal-open{overflow:hidden}.journal-entry .edit-record{border:0;background:none;padding:8px 0;font-size:13px;color:#486457;text-decoration:underline}.account-help{margin-top:22px;border-top:1px solid #d6ded7;padding-top:14px;color:#64766b;font-size:12px}.account-help summary{font-weight:400}.account-help p{margin:10px 0}.records-empty{padding:32px 12px;text-align:center;color:#64766b;background:#fff;border-radius:16px;font-size:14px}.setup .account-tabs{display:none}
@media(min-width:700px){.sheet{inset:0;margin:auto;height:fit-content;max-height:86vh;max-width:520px;border-radius:20px}.account-tabs{bottom:16px;border:1px solid #ccd5cc;border-radius:16px;box-shadow:0 4px 24px #2039320c}}
@media(prefers-reduced-motion:no-preference){.sheet[open]{animation:sheet-in .16s ease-out}@keyframes sheet-in{from{opacity:.4;transform:translateY(16px)}to{opacity:1;transform:translateY(0)}}}
'''

SCRIPT = r'''<script>
(()=>{
document.querySelectorAll('input[data-money]').forEach(input=>{
 const raw=value=>value.replace(/[０-９]/g,c=>String.fromCharCode(c.charCodeAt(0)-65248)).replace(/，/g,',').replace(/．/g,'.').replace(/,/g,'').trim();
 function format(final){
  let before=raw(input.value.slice(0,input.selectionStart||0)).length;const value=raw(input.value);
  if(!value){input.value='';input.setCustomValidity('');return;}
  if(!/^\d*(?:\.\d{0,2})?$/.test(value)||value==='.'){
   input.setCustomValidity('请输入金额，最多两位小数');return;
  }
  input.setCustomValidity('');if(value[0]==='.')before++;
  const parts=value.split('.'),whole=(parts[0]||'0').replace(/^0+(?=\d)/,''),grouped=whole.replace(/\B(?=(\d{3})+(?!\d))/g,',');
  input.value=grouped+(final?'.'+(parts[1]||'').padEnd(2,'0'):parts.length===2?'.'+parts[1]:'');
  if(!final){let position=0,count=0;while(position<input.value.length&&count<before){if(input.value[position]!==',')count++;position++;}input.setSelectionRange(position,position);}
 }
 input.addEventListener('input',()=>format(false));input.addEventListener('blur',()=>format(true));
 input.form?.addEventListener('formdata',event=>{if(input.validity.valid)event.formData.set(input.name,raw(input.value));});
});
const panes=[...document.querySelectorAll('[role=tabpanel]')],dialogs=[...document.querySelectorAll('dialog.sheet')];
if(!panes.length)return;
document.querySelectorAll('[data-current-time]').forEach(input=>input.addEventListener('input',()=>input.dataset.edited='yes'));
function refreshTradeTime(){
 const input=document.querySelector('#trade [data-current-time]');
 if(!input||input.dataset.edited==='yes')return;
 const parts=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(new Date());
 const get=type=>parts.find(p=>p.type===type).value;
 input.value=get('year')+'-'+get('month')+'-'+get('day')+'T'+get('hour')+':'+get('minute');
}
let pane=document.body.dataset.initialTab==='records'?'records':'account',opener=null;
function render(target){
 const tab=target==='records'?'records':target==='account'?'account':(history.state?.accountPane||pane);
 pane=tab;
 panes.forEach(el=>el.hidden=el.id!==tab+'-pane');
 document.querySelectorAll('[role=tab]').forEach(el=>{const active=el.dataset.tab===tab;el.setAttribute('aria-selected',String(active));el.tabIndex=active?0:-1;});
 const sheet=dialogs.find(el=>el.id===target);
 dialogs.forEach(el=>{if(el.open&&el!==sheet)el.close();});
 if(sheet&&!sheet.open)sheet.showModal();
 document.body.classList.toggle('modal-open',!!sheet);
}
function navigate(target){history.pushState({accountPane:target==='records'?'records':target==='account'?'account':pane,mobileAccount:true},'', '#'+target);render(target);}
function closeSheet(){
 const active=dialogs.find(el=>el.open);
 if(active?.id==='confirm'){
  const url=new URL(location.href);url.searchParams.set('view','account');url.hash='account';location.replace(url.href);return;
 }
 if(history.state?.mobileAccount&&dialogs.some(el=>el.id===location.hash.slice(1)))history.back();
 else{history.replaceState({accountPane:pane},'', '#'+pane);render(pane);}
 opener?.focus();
}
document.addEventListener('click',e=>{
 const action=e.target.closest('[data-sheet],[data-tab],[data-close-sheet]');
 if(!action)return;
 if(action.hasAttribute('data-close-sheet')){closeSheet();return;}
 if(action.dataset.sheet){
  if(action.dataset.tradeKind){refreshTradeTime();const kind=action.dataset.tradeKind;document.querySelector('#trade input[name=kind]').value=kind;document.querySelector('#trade-title').textContent=kind==='sell'?'卖出':'买入';document.querySelector('#trade .sheet-close').setAttribute('aria-label','关闭'+(kind==='sell'?'卖出':'买入'));}
  opener=action;navigate(action.dataset.sheet);
 }
 if(action.dataset.tab){navigate(action.dataset.tab);window.scrollTo(0,0);}
});
document.querySelector('[role=tablist]')?.addEventListener('keydown',e=>{
 if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
 e.preventDefault();const target=e.key==='Home'?'account':e.key==='End'?'records':pane==='account'?'records':'account';navigate(target);document.querySelector('[data-tab='+target+']').focus();
});
dialogs.forEach(el=>{
 el.addEventListener('cancel',e=>{e.preventDefault();closeSheet();});
 el.addEventListener('click',e=>{const r=el.getBoundingClientRect();if(e.target===el&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))closeSheet();});
});
window.addEventListener('popstate',()=>render(location.hash.slice(1)||'account'));
window.addEventListener('hashchange',()=>render(location.hash.slice(1)||'account'));
const initial=document.body.dataset.initialSheet;
if(initial){history.replaceState({accountPane:initial.startsWith('void-')?'records':'account'},'', '#'+initial);render(initial);}
else render(location.hash.slice(1)||pane);
})();
</script>'''
