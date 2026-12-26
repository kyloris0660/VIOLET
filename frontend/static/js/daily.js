/* Daily library views. Untrusted labels and provider text always go through textContent. */
(() => {
    const one = s => document.querySelector(s);
    const all = s => [...document.querySelectorAll(s)];
    const center = one('#v-sync'), grid = one('#gallery-grid'), proof = one('#v-proof');
    const el = (name, content, cls) => {
        const node = document.createElement(name);
        if (content !== undefined) node.textContent = content;
        if (cls) node.className = cls;
        return node;
    };
    const say = (id, content) => { const node = one(id); if (node) node.textContent = content; };
    const get = async (path, opts) => {
        const response = await fetch('/api/daily/' + path, {cache:'no-store', credentials:'same-origin', ...opts});
        if (!response.ok) throw new Error(String(response.status));
        return response.json();
    };
    const ago = value => value ? new Intl.DateTimeFormat('zh-CN', {
        month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit', hour12:false
    }).format(new Date(value)) : '尚无记录';
    const amount = x => Intl.NumberFormat('zh-CN').format(x || 0);
    const state = {
        ready:'可用', new:'新增', duplicate:'已去重', queued:'待入库', pending:'待处理', retry:'等待重试',
        awaiting_provider:'等待来源通道', awaiting_terms:'待补词', awaiting_budget:'待对账', deferred:'暂缓',
        downstream:'处理中', weak:'线索不足', non_target:'非目标，跳过打标', not_applicable:'无需处理',
        conflict:'线索冲突', remote_unavailable:'远端不可用', private:'无查看权限', exhausted:'已达尝试上限',
        page_mismatch:'页码不符', identity_mismatch:'来源身份不符', authentication:'认证失效',
        rate_limited:'来源限流', provider_response:'待核实响应', transport:'网络暂不可用', cooldown:'等待请求间隔',
        paused:'已暂停', failed:'失败', blocked:'需排查', attention:'需处理', importing:'入库中',
        waiting:'等待新图', complete:'处理完成', scan:'正在检查目录', import:'正在入库', source:'正在核实来源',
        local:'正在离线处理', disabled:'自动同步已关闭', root_changed:'目录身份变更', scope_changed:'授权范围已变化',
        sync_busy:'已有任务运行中', space_reserve:'磁盘余量不足', binding_mismatch:'部署信息不一致',
        credential_unavailable:'来源凭据暂不可用', provider_identity:'来源组件待核对', unexpected_route:'来源接口已变化',
        temporary:'稍后重试', terminal:'已终止', ignored:'已忽略', deferred_diagnosis:'等待诊断',
        read_timeout:'读取超时', content_changed_after_plan:'文件已变化', corrupted_image:'图片损坏',
        model_changed:'模型已变化', writer_busy:'已有同步进程', activation_mismatch:'等待核准版本',
        class_changed:'分类已调整', permission_denied:'无法访问', release_changed:'版本已变化',
        localization:'等候译名或关联', not_configured:'未启用', anime:'动漫', illustration:'插画',
        non_anime:'非动漫', unknown:'不确定', unclassified:'尚未分类'
    };
    const label = v => state[v] || (v ? '需检查' : '未开始');
    const section = document.body.dataset.section;
    all('#main-header nav a, .v-quick a').forEach(a => {
        if (a.getAttribute('href') === location.pathname ||
            (section === 'album' && a.getAttribute('href') === '/albums')) a.setAttribute('aria-current','page');
    });
    if (one('#main-header')) {
        one('#main-header').addEventListener('focusin', e => e.currentTarget.classList.remove('-translate-y-full'));
        document.addEventListener('keydown', e => {
            if (e.key !== '/' || e.altKey || e.ctrlKey || e.metaKey || e.isComposing ||
                e.target.closest('input,select,textarea,[contenteditable]')) return;
            const active = all('input[name=q]').find(x => x.offsetWidth);
            if (active) { e.preventDefault(); active.focus(); active.select(); }
        });
    }
    if (location.hash === '#dynamic-library-sync-section' && one('#v-manual')) one('#v-manual').open=true;
    const backKey='violet.gallery.back';
    const main=one('#main-scroll');
    if (grid || one('#album-contents') || center) {
        document.addEventListener('click', e => {
            if (!e.target.closest('a[href^="/media/"]')) return;
            const ids=[...new Set(all('#gallery-grid .gallery-item a,#album-contents .gallery-item a,#v-list a.v-row')
                .map(a=>a.pathname.match(/^\/media\/(\d+)$/)?.[1]).filter(Boolean))];
            sessionStorage.setItem(backKey,JSON.stringify({where:location.pathname+location.search,y:main.scrollTop,ids}));
        },true);
        const prev=JSON.parse(sessionStorage.getItem(backKey)||'null');
        if (prev?.where === location.pathname+location.search && prev.y>0) {
            const observer = new MutationObserver(() => {
                if (main.scrollHeight >= prev.y + main.clientHeight - 4) {
                    main.scrollTop=prev.y;
                    observer.disconnect();
                    sessionStorage.removeItem(backKey);
                }
            });
            observer.observe(main,{childList:true,subtree:true});
            window.setTimeout(()=>observer.disconnect(),3500);
        }
    }
    if (one('#v-return')) {
        const prev=JSON.parse(sessionStorage.getItem(backKey)||'null');
        if (prev && /^\/(?:album\/\d+|daily)?(?:\?|$)/.test(prev.where)) {
            one('#v-return').href = prev.where;
            if (prev.where.startsWith('/daily')) say('#v-return','← 返回同步中心');
            else if (prev.where.startsWith('/album')) say('#v-return','← 返回相册');
            else if (prev.where.includes('q=')) say('#v-return','← 返回结果');
            const ids=Array.isArray(prev.ids)?prev.ids.filter(x=>/^\d+$/.test(x)):[];
            const i=ids.indexOf(location.pathname.split('/')[2]);
            if(i>=0 && ids.length>1) {
                const nav=el('div',undefined,'v-actions');
                const links=[-1,1].map(dir=>{
                    const link=el('a', dir<0?'上一张':'下一张','v-action');
                    if(ids[i+dir]) link.href='/media/'+ids[i+dir]+location.search;
                    else link.setAttribute('aria-disabled','true');
                    return link;
                });
                nav.append(links[0],el('span',(i+1)+' / '+ids.length),links[1]);
                one('.v-detail-nav span').replaceWith(nav);
                document.addEventListener('keydown',e=>{
                    if (e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey ||
                        e.target.closest('input,select,textarea,[contenteditable]') || one('#fullscreen-overlay.active')) return;
                    const dir=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;
                    if(dir && ids[i+dir]) { e.preventDefault(); links[dir===1?1:0].click(); }
                });
            } else say('.v-detail-nav span','点击图片放大');
        }
    }
    const statusMessage = (msg, retry=false) => {
        const panel=one('#v-message');
        if (!panel) return;
        panel.hidden=!msg;
        panel.replaceChildren(el('span',msg));
        if (retry) {
            const btn=el('button','重新连接','v-link');
            btn.onclick=()=>refresh(true);
            panel.append(btn);
        }
    };
    if (grid) {
        window.addEventListener('violet:results', event => {
            const {total, empty, error}=event.detail;
            say('#v-total',error ? '未能加载' : amount(total)+' 张');
            one('#v-recover').hidden=!(empty || error);
            if (empty || error) say('#popular-tags','暂无标签');
            if (error) say('#v-recover p','暂时无法连接图库，检查服务后可重新载入。');
        });
    }
    if (one('#albums-grid')) {
        const albums=one('#albums-grid');
        new MutationObserver(()=>say('#v-album-count',albums.querySelectorAll('a[href^="/album/"]').length+' 个相册'))
            .observe(albums,{subtree:true,childList:true});
    }
    const termKinds={title:'作品',work_id:'作品号',page:'页码',artist:'作者',artist_alias:'作者别名',
        artist_name:'署名',context:'作品语境',surface:'原词片段',translation:'中文',source_tag:'原词',
        work:'作品关联',character:'角色关联',approved_alias:'有据别名'};
    const detail = async () => {
        const id=location.pathname.match(/^\/media\/(\d+)/)?.[1];
        if (!id || !proof) return;
        try {
            const a=await get('media/'+id);
            if (!a.items.length) { proof.hidden=true; return; }
            proof.replaceChildren(el('h2','处理依据'));
            proof.hidden=false;
            const local=a.items.find(x=>x.stages.local==='ready')||a.items[0];
            proof.append(el('p','离线 · '+label(local.class_name)+'　'+label(local.stages.local)));
            if (local.tags) proof.append(el('p',local.tags+' 个可用标签，'+(local.translated||0)+' 个已有中文。建议不确认身份。','v-muted'));
            for (const x of a.sources) {
                const heading=el('h3','Pixiv · '+x.work+' / p'+x.page,'v-subheading');
                proof.append(heading);
                const wrap=el('div',undefined,'v-terms');
                for (const t of x.terms) {
                    const tag=el('a',undefined,'v-term');
                    tag.append(el('small',termKinds[t.kind]||'来源'),el('span',t.original?t.original+' · '+t.label:t.label));
                    tag.href='/?q='+encodeURIComponent(/[\s:]/.test(t.label)?'"'+t.label.replaceAll('"','')+'"':t.label);
                    wrap.append(tag);
                }
                proof.append(wrap);
            }
            for (const item of a.items) {
                if (item.stages.source!=='ready') proof.append(el('p','来源 · '+label(item.stages.source),'v-muted'));
                if (item.stages.source_translation && item.stages.source_translation!=='ready')
                    proof.append(el('p','来源译名与关联 · '+label(item.stages.source_translation),'v-muted'));
                if (item.graph?.pending) proof.append(el('p',item.graph.pending+' 项候选关联待判定，原词仍可查。','v-muted'));
            }
            const link=el('a','查看同步进度 →','v-link');
            link.href='/daily'; proof.append(link);
        } catch {
            proof.hidden=false;
            const retry=el('button','来源暂不可用，重新加载','v-link');
            retry.onclick=detail;
            proof.replaceChildren(retry);
        }
    };
    if (proof) detail();
    if (!center && !one('[data-daily-brief]')) return;
    const filterNames=['all','new','duplicate','source','searchable','pending','translation','attention'];
    const requested=new URLSearchParams(location.search).get('kind');
    let kind=filterNames.includes(requested)?requested:'all';
    let start=0, generation=0, latest=null, busy=false, activeRequest=0, lastList='';
    const enableLabels={pause:'暂停',resume:'继续',enable:'启用自动同步',disable:'关闭自动同步'};
    function renderStatus(x) {
        const t=x.totals;
        const running=x.enabled&&!x.paused;
        const bad=x.runtime!=='running' && running;
        const message=!x.enabled?state.disabled:x.paused?state.paused:bad?label(x.runtime):
            x.lanes.scan_only?'只检查，未派发':label(x.progress.action||'waiting');
        all('[data-daily-brief]').forEach(a=>{
            a.hidden=false;
            a.replaceChildren(el('span','','v-dot'),el('span',message),el('b',t.attention?amount(t.attention)+' 项异常':amount(t.queued)+' 待入库'));
            a.href=t.attention?'/daily?kind=attention':'/daily';
        });
        document.body.dataset.sync=running&&!bad?'active':'paused';
        if (grid) {
            if (latest!==null && t.newest>latest) {
                const btn=one('#v-new'); btn.hidden=false; btn.onclick=()=>location.assign('/?sort=uploaded_at&order=desc');
            }
            latest=t.newest;
        }
        if (!center) return;
        generation=x.generation;
        const o=x.lanes;
        say('#v-root','日常目录 #'+x.root+(x.active?'':' · 未连接'));
        say('#v-state',message);
        say('#v-time','上次扫描 '+ago(x.progress.scan_at)+'　·　上次处理 '+ago(x.progress.success));
        const metrics=[['已发现',t.total,'all'],['新入库',t.added,'new'],['补来源',t.sources,'source'],
            ['可检索',t.searchable,'searchable'],['待补词',t.translating,'translation'],['需处理',t.attention,'attention']];
        const panel=one('#v-metrics');
        if (!panel.children.length) {
            for (const [name,,target] of metrics) {
                const btn=el('button'); btn.dataset.filter=target; btn.append(el('span',name),el('b','0')); panel.append(btn);
            }
        }
        metrics.forEach(([,count],i)=>panel.children[i].lastChild.textContent=amount(count));
        const done=t.added+t.duplicates;
        one('#v-progress').max=t.total||1;
        one('#v-progress').value=done;
        say('#v-eta','入库与去重 '+amount(done)+' / '+amount(t.total)+' 个来源版本　·　'+amount(t.queued)+' 待入库');
        const imp=!t.queued?'本批无待入库':x.eta===null?'入库耗时待估算':'入库还需约 '+Math.ceil(x.eta/60)+' 分钟';
        const finish=t.complete===t.total?'适用步骤已完成':x.finish!=null?'全部还需约 '+Math.ceil(x.finish/60)+' 分钟':
            '全部耗时未定'+(t.translating?'，有待补词项':t.attention?'，有待处理项':'，正在积累样本');
        say('#v-latest',imp+'　·　'+finish+'　·　已完成 '+amount(t.complete)+' 项');
        one('#v-actions').hidden=false;
        const btn=one('#v-actions button'); btn.dataset.action=!x.enabled?'enable':x.paused?'resume':'pause';
        btn.textContent=enableLabels[btn.dataset.action];
        one('[data-action=check]').disabled=!running;
        one('#v-disable').hidden=!x.enabled;
        one('#v-retry').hidden=kind!=='attention'||!running;
        const facts=(node,pairs)=>node.replaceChildren(...pairs.flatMap(([k,v])=>[el('dt',k),el('dd',v)]));
        facts(one('#v-settings'),[
            ['自动运行',x.enabled?(x.paused?'暂停':o.released?'已启用':'小批核验'):'已关闭'],
            ['CLIP / WD',o.local?'本机离线':'暂停'],['Pixiv 元数据',o.online?'已启用':o.source?'仅缓存'+(x.provider_stop?' · '+label(x.provider_stop):''):'已暂停'],
            ['OpenAI 文本',o.paid && x.budget.verified?'按需':'等待对账'],['待补词与判定',amount(x.terms)]]);
        const usd=n=>n===null?'未核实':'$'+(n/1000000).toFixed(4);
        const bill=el('dl');
        facts(bill,[['当月合计',x.budget.verified?usd(x.budget.months.beijing.gross):'未核实'],
            ['本地已结',usd(x.budget.local.settled)],['在途及未决',usd(x.budget.local.pending)],['剩余额度',usd(x.budget.remaining)]]);
        one('#v-budget').replaceChildren(bill);
        facts(one('#v-diagnostics'),[['部署',x.release],['云端占位',amount(x.progress.scan?.cloud)],['已去重',amount(t.duplicates)],
            ['非目标',amount(t.skipped)],['最早待办',ago(t.oldest)],['最近错误',x.progress.error||'无'],
            ['近 24 小时净积压',amount(t.today_seen-t.today_imported)+' 项'],['模型候选','Luna / Sol / Astra']]);
        if (x.progress.error) statusMessage('最近一次异常 · '+label(x.progress.error)+'。未受影响的部分仍可继续。');
    }
    async function list() {
        if(!center) return;
        const which=++activeRequest;
        const data=await get('items?kind='+kind+'&start='+start);
        if (which!==activeRequest) return;
        const container=one('#v-list');
        container.setAttribute('aria-busy','false');
        all('#v-tabs button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===kind)));
        one('#v-prev').disabled=start===0;
        one('#v-next').disabled=!data.more;
        say('#v-number',data.items.length?'第 '+(1+start/24)+' 页':'');
        const token=JSON.stringify([kind,start,data.items]);
        if(token===lastList) return;
        lastList=token;
        const fragment=document.createDocumentFragment();
        for (const v of data.items) {
            const row=el(v.media_id?'a':'div',undefined,'v-row');
            if (v.media_id) {
                row.href='/media/'+v.media_id;
                const img=el('img');img.loading='lazy';img.alt='';img.src='/api/media/'+v.media_id+'/thumbnail';
                row.append(img);
            } else row.append(el('div','…','v-placeholder'));
            const info=el('div');
            info.append(el('strong',v.media_id?'#'+v.media_id:'待入库 · '+v.label),
                el('span',v.work?'Pixiv '+v.work+' / p'+(v.page??'—'):label(v.stages.import),'v-muted'));
            info.append(el('small','发现 '+ago(v.first_seen)+(v.visible?'　可见 '+ago(v.visible):''),'v-muted'));
            const trace=el('details',undefined,'v-trace');
            trace.append(el('summary','进度详情'), el('small','离线 '+ago(v.local_at)+'　来源 '+ago(v.source_at)+'　完成 '+ago(v.complete_at)));
            trace.onclick=e=>e.stopPropagation();
            info.append(trace);
            const lanes=el('div',undefined,'v-lanes');
            const progress=[['离线',v.stages.local],['来源',v.stages.source],['标签译名',v.stages.translation]];
            if (v.stages.source_translation) progress.push(['来源补词',v.stages.source_translation]);
            for (const [lane,code] of progress) {
                const item=el('span',lane+' · '+label(code));
                item.dataset.result=code;
                lanes.append(item);
            }
            if(v.local_error||v.source_error||v.reason && ['deferred','retry'].includes(v.state))
                lanes.append(el('small',label(v.local_error||v.source_error||v.reason),'v-warning'));
            row.append(info,lanes);fragment.append(row);
        }
        if(!data.items.length) fragment.append(el('p',kind==='attention'?'没有需要处理的异常。':'当前筛选下还没有记录。','v-empty'));
        container.replaceChildren(fragment);
    }
    async function refresh(force=false) {
        if (busy || (!force && document.hidden)) return;
        busy=true;
        try {
            const x=await get('status'+(center?'?more=true':''));
            if (!x.installed) {
                if (center) {say('#v-state','此版本未配置日常同步'); statusMessage('可在管理工具中检查已有的手动同步。');}
                return;
            }
            statusMessage('');
            renderStatus(x);
            if(center && !one('#v-list details[open]')) await list();
        } catch {
            statusMessage('暂时无法获取同步状态。请确认服务和登录状态。',true);
            all('[data-daily-brief]').forEach(a=>{a.hidden=false; a.textContent='同步状态未知 →';});
        } finally {busy=false;}
    }
    if(center) {
        center.addEventListener('click',async e=>{
            const button=e.target.closest('button');
            if(!button||button.disabled) return;
            try {
                if (button.dataset.filter) {
                    kind=button.dataset.filter;start=0;
                    history.replaceState(null,'','/daily?kind='+kind);
                    one('#v-retry').hidden=kind!=='attention'||one('[data-action=check]').disabled;
                    return await list();
                }
                if (button.id==='v-next'||button.id==='v-prev') {
                    start=Math.max(0,start+(button.id==='v-next'?24:-24));
                    await list();
                    one('#v-tabs').scrollIntoView({block:'center'});
                    return;
                }
                if (!button.dataset.action) return;
                const act=button.dataset.action;
                if (act==='disable'&&!confirm('关闭后不再自动检查和处理，已有图片与账本会保留。继续吗？')) return;
                button.disabled=true;
                try {
                    await get(act+'?generation='+generation,{method:'POST',headers:{'X-Violet-Intent':'daily'}});
                } finally {button.disabled=false;}
                await refresh(true);
            } catch (error) {
                statusMessage(error.message==='403'?'需要在本机登录并开启管理模式。':'状态有变化，请刷新后再试。',true);
            }
        });
    }
    refresh(true);
    setInterval(()=>refresh(),center?7000:30000);
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
})();
