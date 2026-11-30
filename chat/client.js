'use strict';
const messages=document.querySelector('#messages'),status=document.querySelector('#status'),form=document.querySelector('#form'),input=document.querySelector('#message');
let last='';
async function refresh(){
 try{
  const response=await fetch('/api/messages',{cache:'no-store'});
  if(!response.ok)throw Error();
  const data=await response.json(), key=JSON.stringify(data.messages.map(x=>x.id));
  if(last!==key){
   messages.replaceChildren(...data.messages.map(m=>{
    const li=document.createElement('li'),time=document.createElement('small');
    time.textContent=new Date(m.createdAt).toLocaleString('uk-UA');
    li.append(time,document.createTextNode(m.text));return li;
   }));
   last=key;
  }
  status.textContent='Онлайн · локальний режим';
 }catch{status.textContent='Немає зв’язку із сервером';}
}
form.addEventListener('submit',async e=>{
 e.preventDefault();const button=form.querySelector('button');button.disabled=true;
 try{
  const response=await fetch('/api/messages',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:input.value})});
  if(!response.ok)throw Error();input.value='';await refresh();
 }catch{status.textContent='Не вдалося надіслати повідомлення';}
 finally{button.disabled=false;}
});
refresh();setInterval(refresh,3000);
