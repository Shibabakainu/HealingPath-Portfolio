/* Canonical backend profile in RAM only. No defaults, storage or inference. */
(function(root){
  function validate(value){
    if(!value||!Number.isInteger(value.revision)||value.revision<1)throw new Error('profile');
    for(const key of ['green_pref','water_pref','open_pref'])if(typeof value[key]!=='number'||!Number.isFinite(value[key])||value[key]<0||value[key]>1)throw new Error('profile');
    if(typeof value.max_accept_min!=='number'||!Number.isFinite(value.max_accept_min)||value.max_accept_min<=0||!['walk','bicycle','public_transport','car'].includes(value.transport_mode))throw new Error('profile');
    return Object.freeze(Object.fromEntries(['green_pref','water_pref','open_pref','max_accept_min','transport_mode','revision'].map(k=>[k,value[k]])));
  }
  function create(auth){
    let canonical=null,pending=null,version=0;
    function clear(){version++;canonical=null;pending=null;}
    async function load(force=false){
      if(pending)return pending;
      if(canonical&&!force)return canonical;
      const token=version;
      pending=(async()=>{try{const value=validate(await auth.request('/api/profile'));if(token!==version)throw new Error('stale');canonical=value;return value;}catch(error){if(token===version)canonical=null;throw error;}finally{if(token===version)pending=null;}})();
      return pending;
    }
    async function save(input){
      if(!canonical||pending)throw new Error('profile_not_ready');
      const previous=canonical,token=++version;
      pending=(async()=>{try{
        validate({...input,revision:previous.revision});
        const value=validate(await auth.write('/api/profile',{...input,expected_revision:previous.revision},'PUT'));
        if(token!==version)throw new Error('stale');canonical=value;return value;
      }catch(error){if(token===version)canonical=null;throw error;}finally{if(token===version)pending=null;}})();
      return pending;
    }
    return {load,save,clear,get:()=>canonical};
  }
  const api={validate,create};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.HealingPathProfile=api;
})(typeof window!=='undefined'?window:globalThis);
