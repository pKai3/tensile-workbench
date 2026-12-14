/* Folder selection must happen directly in the click handler for native browser UI. */
export default {render({el,model}) {
  el.classList.add('tw-ra-import');
  const button=document.createElement('button'),input=document.createElement('input');
  button.type='button';button.textContent='Import folder';button.className='jupyter-button widget-button';
  input.type='file';input.multiple=true;input.setAttribute('webkitdirectory','');input.setAttribute('directory','');
  input.accept='.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp';el.append(button,input);
  let disposed=false,pending=null,timer=null;
  const ack=message=>{
    if(message.action==='ack'&&pending?.id===message.request_id){
      clearTimeout(timer);const resolve=pending.resolve;pending=null;resolve(message.error||'');
    }
  };
  model.on('msg:custom',ack);
  button.onclick=()=>input.click();
  input.onchange=async()=>{
    const files=[...input.files].filter(file=>/\.(png|jpe?g|tiff?|bmp|webp)$/i.test(file.name));
    if(!files.length){button.textContent='Import folder';input.value='';return;}
    button.disabled=true;model.send({action:'start'});let imported=0;const errors=[];
    try {
      for(const [index,file] of files.entries()){
        if(disposed)break;
        button.textContent=`Importing ${index+1}/${files.length}…`;
        if(file.size>80*1024*1024){errors.push(file.name+': exceeds 80 MB.');continue;}
        const bytes=await file.arrayBuffer();if(disposed)break;
        const id=crypto.randomUUID();
        const error=await new Promise(resolve=>{
          pending={id,resolve};
          timer=setTimeout(()=>{pending=null;resolve('Upload acknowledgement timed out.');},120000);
          model.send({action:'image',request_id:id,name:file.name,relative_path:file.webkitRelativePath||file.name},{},[bytes]);
        });
        if(error)errors.push(file.name+': '+error);else imported++;
      }
    } catch(error){errors.push(String(error));}
    finally {
      if(!disposed){model.send({action:'finish',imported,errors});button.disabled=false;button.textContent='Import folder';input.value='';}
    }
  };
  return()=>{disposed=true;clearTimeout(timer);pending?.resolve('Folder import closed.');model.off('msg:custom',ack);el.replaceChildren();};
}};
