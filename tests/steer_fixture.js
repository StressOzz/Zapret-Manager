// Only fictitious names and local in-memory responses. No transport.
const opt = window.scenario || {};
const startDemo=location.search==='?start';
if (location.search==='?reset') {
	try { ['stars','view'].forEach(k=>localStorage.removeItem('zm.steer.simple.'+k)); } catch (_) {}
}
const count = opt.count ?? 63;
const nodes = Array.from({length: count}, (_, i) => ({
	index: i + 1, name: ['Север','Запад','Восток','Юг'][i % 4] + ' · ' + String(i + 1).padStart(2, '0'),
	proto: i % 6 === 5 ? 'hysteria2' : 'vless', type: i % 6 === 5 ? 'quic' : i % 3 ? 'tcp' : 'ws',
	security: i % 3 && i % 6 !== 5 ? 'reality' : 'tls'
}));
nodes.forEach(n => { if (n.proto === 'vless') n.fm_name = n.name; });
const services = [
	['youtube','YouTube',true], ['telegram','Telegram',true], ['discord','Discord',true],
	['instagram','Instagram'], ['spotify','Spotify'], ['netflix','Netflix',true],
	['twitch','Twitch'], ['whatsapp','WhatsApp'], ['facebook','Facebook'], ['x','X / Twitter'],
	['github','GitHub',true], ['reddit','Reddit'], ['linkedin','LinkedIn'], ['tiktok','TikTok'],
	['pinterest','Pinterest'], ['chatgpt','ChatGPT'], ['vimeo','Vimeo'], ['zoom','Zoom'],
	['media','Кино и музыка',true,true], ['games','Игры',false,true], ['news','Новости',false,true],
	['books','Книги',false,true], ['art','Искусство',false,false,'Коллекция'],
	['study','Учёба',false,false,'Коллекция'], ['custom','Мои адреса']
].map(([id,name,on,cat,group]) => ({id,name,on:!!on,cat,group}));
const live = nodes[0]?.name || '';
const sub = {has:true,ext:true,kind:'url',title:'Пример подписки',url:'https://demo.invalid/list',
	node:live,list:{nodes,usable:count,fm:{}},vpn:{up:true,node:live},lat_mode:'real',...opt.sub};
if(!window.scenario) {
	nodes.forEach(n => {if(n.fm_name) n.fm_default=n.index%5===2;});
	sub.list.fm={fm_on:[nodes[3].name],fm_off:[nodes[6].name]};
	sub.ping=Object.fromEntries(nodes.map((n,i)=>[n.name,i%17===13?0:24+(i*11)%143]));
}
const state = {installed:true,steer_running:true,version:'2.8.4',latest:'2.8.4',ext:true,has_sub:true,
	exit:'vpn',exit_want:'vpn',vpn_up:true,vpn_live:true,main_vpn:{state:sub.vpn,pinned:live},
	tunnels:[],devices:[],onfail:'drop',services,lists:{},catalog:{},...opt.state};
if (startDemo) {
	state.has_sub=false; state.exit='none'; state.steer_running=false;
	state.services.forEach(s=>s.on=false); sub.has=false;
}
if (location.search==='?offline') {
	state.vpn_live=false; sub.vpn.up=false;
	sub.ping=Object.fromEntries(nodes.map((n,i)=>[n.name,i%3 ? 40+i:0]));
}
window.calls = [];
zm.pollJob = (id, log, done) => setTimeout(() => done(true), 20);
zm.steerStatus = async () => structuredClone(state);
zm.systemStatus = zm.awgStatus = async () => ({});
zm.steerAction = async (action, arg) => {
	window.calls.push([action,action==='sub_set'?'demo':arg]);
	document.querySelector('main').setAttribute('data-called-' + action, 'true');
	if (opt.delay?.[action]) await new Promise(resolve => setTimeout(resolve, opt.delay[action]));
	if (opt.fail === action) return {error:'Тестовая ошибка'};
	if (action==='sub_set') {
		state.has_sub=true; state.exit='vpn'; state.steer_running=true; sub.has=true;
		return {};
	}
	if (action==='diag') return {human:state.vpn_live===false
		? [{v:'fail',what:'Нет связи с VPN',why:'Через выбранный сервер нет ответа.',tip:'Проверьте серверы и выберите отвечающий.'}]
		: [{v:state.stopped?'warn':'ok',what:state.stopped?'Steer выключен':'Подключение активно'}]};
	if (action==='checkall') return {groups:[{id:'checks',title:'Проверки',
		items:['Служба','DNS','Правила'].map(what=>({v:'ok',what}))}]};
	if (action==='explain') {
		const [target,src]=arg.split('|');
		const hit=state.services.find(s=>s.id===target.split('.')[0]);
		const d=src && state.devices.find(x=>x.key===(src.endsWith('10')?'02:00:00:00:00:01':'02:00:00:00:00:02'));
		const excluded=(opt.exclude || '').split('\n').filter(Boolean).some(h=>target===h || target.endsWith('.'+h));
		const anyOnly=state.devices.some(x=>x.mode==='only');
		const via=d?.mode==='all'||(hit?.on&&(!src||!anyOnly||d?.mode==='only'));
		const verdict=state.stopped||state.exit==='none'?'off':d?.mode==='byp'?'devbyp':excluded?'exclude':via?'vpn':'direct';
		return {target,verdict,src,src_mode:d?.mode,node:verdict==='vpn'?sub.vpn.node:'',where:hit?[{state:hit.on?'on':'off',name:hit.name}]:[]};
	}
	if (action === 'sub_status') return structuredClone(arg && opt.secondary || sub);
	if (action === 'list_get' && ['custom','exclude'].includes(arg)) {
		const content = opt[arg] || '';
		if (opt.hold === arg) {
			await new Promise(resolve => { window.releaseRead = resolve; });
			document.querySelector('main').setAttribute('data-read',arg);
		}
		return {content,domains:content ? 1 : 0,subnets:0};
	}
	if (action === 'list_set' && arg.startsWith('custom')) {
		opt.custom = arg.split('|')[1];
		return {saved:true};
	}
	if (action === 'list_set' && arg.startsWith('exclude|')) {
		opt.exclude = arg.slice(8);
		return {saved:true};
	}
	if (action === 'list_reset' && arg === 'exclude') {
		opt.exclude = '';
		return {saved:true};
	}
	if (action === 'devices') return {devices:[
		{name:'Ноутбук',ip:'192.0.2.10',mac:'02:00:00:00:00:01'},
		{name:'Телефон',ip:'192.0.2.11',mac:'02:00:00:00:00:02'}
	]};
	if (action === 'sub_tcp') return {results:Object.fromEntries(arg.split(',').map(i =>
		[i, {ok:i%13!==0,ms:20+Number(i)}]))};
	if (action === 'sub_probe' && opt.incomplete === Number(arg)) return {over:true};
	if (action === 'sub_probe') return {results:[{ok:parseInt(arg)%11!==0,ttfb_ms:35+parseInt(arg)}]};
	if (action === 'lists') {
		const part = arg.match(/^~([^~]+)~(.*)$/);
		if (part) state.sections.find(s => s.id === part[1]).services = part[2].split(',').filter(Boolean);
		else state.services.forEach(s => {s.on = arg.split(',').includes(s.id);});
	}
	if (action === 'sub_node') {
		sub.node = arg;
		sub.vpn.node = arg || live; sub.vpn.up=true; state.vpn_live=true;
	}
	if (action === 'lat_mode') return {mode:sub.lat_mode = arg};
	if (action === 'onfail') state.onfail = arg;
	if (action === 'devs_set') state.devices = arg.split('\n').filter(Boolean).map(line => {
		const [mode,key,name] = line.split('|');
		return {mode,key,name};
	});
	if (action==='sub_update') return {};
	if (action==='sub_fm' && opt.noWrite) return {};
	if (action==='sub_fm' && opt.failRefresh) opt.fail='sub_status';
	if (action === 'sub_fm') {
		const scoped = arg.match(/^~([^~]+)~(.*)$/);
		const selection = scoped ? opt.secondary : sub;
		const rule = scoped ? scoped[2] : arg;
		const name = rule.slice(rule.indexOf(':')+1);
		for (const mode of ['on','off']) {
			const list = (selection.list.fm['fm_'+mode] || []).filter(n => n !== name);
			if (rule.startsWith(mode+':')) list.push(name);
			selection.list.fm['fm_'+mode] = list;
		}
	}
	if (action === 'stop' || action === 'start') state.stopped = action === 'stop';
	if (['lists','sub_node','sub_fm','devs_set','start','stop','onfail'].includes(action)) return opt.saved ? {saved:true} : {};
	if (['list_get','stllog','lan_list','tun_list'].includes(action)) return {};
	return {error:'Демо без роутера. Эта операция доступна только в панели.'};
};
document.addEventListener('click', e => { if (e.target.closest('a')) e.preventDefault(); });
function setTheme(dark) {
	document.documentElement.dataset.theme = dark ? 'dark' : 'light';
	document.documentElement.classList.toggle('zm-theme-dark',dark);
}
setTheme(!opt.light);
document.querySelector('#theme').onclick = () => setTheme(document.documentElement.dataset.theme !== 'dark');
try { localStorage.setItem('zm.steer.tab',opt.tab || 'svc'); } catch (_) {}
// The demo supplies its own fictitious subscription. Never prompt for real credentials.
if (startDemo) {
	new MutationObserver(() => {
		const field=document.querySelector('[data-quick="link"]');
		if(!field || field.readOnly) return;
		field.readOnly=true; field.type='text'; field.value='https://demo.invalid/list';
		field.dispatchEvent(new Event('input'));
	}).observe(document.querySelector('main'),{childList:true,subtree:true});
}
document.querySelector('main').appendChild(viewSteer.render(structuredClone(state)));
if (!window.scenario && !startDemo) document.querySelector('[data-quick="tab-servers"]').click();
