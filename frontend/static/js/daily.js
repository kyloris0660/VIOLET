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
        awaiting_provider:'等待来源通道', awaiting_terms:'待补词', awaiting_budget:'待处理公开词',needs_context:'缺少语境',unknown_execution:'结果待核',unknown_cost:'用量待核',month_limit:'本月额度不足，月窗更新后重试',verified:'已收到结果',idle:'暂无可派发词',off:'已停用',key_invalid:'凭据无效',permission:'模型无权限',unknown_receipt:'回执待核', deferred:'暂缓',
        downstream:'处理中', weak:'线索不足', non_target:'非目标，跳过打标', not_applicable:'无需处理',
        conflict:'线索冲突', remote_unavailable:'远端不可用', private:'无查看权限', exhausted:'已达尝试上限',
        page_mismatch:'页码不符', identity_mismatch:'来源身份不符', authentication:'认证失效',
        rate_limited:'来源限流', provider_response:'待核实响应', transport:'网络暂不可用', cooldown:'等待请求间隔',
        paused:'已暂停', failed:'失败', blocked:'需排查', attention:'需处理', importing:'入库中',
        waiting:'等待新图', complete:'处理完成', scan:'正在检查目录', import:'正在入库', source:'正在核实来源',
        library:'正在核对图库来源', refresh:'正在更新来源', hydration:'正在核对云端版本',
        paid:'正在补充译名和关联', starting:'启动中', upgrade:'等待复核',
        local:'正在离线处理', disabled:'自动同步已关闭', root_changed:'目录身份变更', scope_changed:'授权范围已变化',
        sync_busy:'已有任务运行中', space_reserve:'磁盘余量不足', binding_mismatch:'部署信息不一致',
        credential_unavailable:'来源凭据暂不可用', provider_identity:'来源组件待核对', unexpected_route:'来源接口已变化',
        temporary:'稍后重试', terminal:'已终止', ignored:'已忽略', deferred_diagnosis:'等待诊断',
        read_timeout:'读取超时', content_changed_after_plan:'文件已变化', corrupted_image:'图片损坏',
        model_changed:'模型已变化', writer_busy:'已有同步进程', activation_mismatch:'等待核准版本',
        class_changed:'分类已调整', permission_denied:'无法访问', release_changed:'版本已变化',
        localization:'等候译名或关联', not_configured:'未启用', anime:'动漫', illustration:'插画',
        non_anime:'非动漫', unknown:'不确定', unclassified:'尚未分类',needs_context:'缺少作品语境',
        needs_evidence:'待补证据', missing_other:'无可比对象', ambiguous:'有同名歧义', context_mismatch:'作品语境不同',
        translated:'已有译名',original:'保留原词',withdrawn:'已撤回',reused:'沿用已核关系',cannot_link:'不关联',
        manual:'手动停用',published:'已入库',staged:'已下载并校验',downloading:'正在下载',cancelled:'已取消',
        rolling_limit:'达到 24 小时限额', access_denied:'无读取权限',provider_offline:'等待 iCloud 恢复',
        cloud_request_failed:'云端读取失败',cloud_properties:'云文件属性异常',record_unavailable:'暂未读到该版本',attempts_exhausted:'相同版本已达三次',prior_stage:'旧版暂存待核',jfif_invalid_jpeg:'JPEG 内容校验未通过',
        historical_gap:'历史漏图',unregistered:'未登记图片',changed:'文件换版',restore:'副本缺失',
        manual_hold:'等待复核',needs_review:'需要复核',interrupted:'中断后待续',stage_review:'暂存待核',
        missing_context:'缺少可核语境',source_changed:'来源版本变化', stage_changed:'暂存校验未通过',
        file_changed:'文件已更换',partial_read:'未读完',import_review:'入库待核',
        provider_or_read:'提供方或读取异常',attempts_exhausted:'尝试已用完',cache_incomplete:'缓存不完整'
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
            if (!e.target.closest('a[href^="/media/"]')||e.target.closest('.v-trace')) return;
            const ids=[...new Set(all('#gallery-grid .gallery-item a,#album-contents .gallery-item a,#v-list a.v-row')
                .map(a=>a.pathname.match(/^\/media\/(\d+)$/)?.[1]).filter(Boolean))];
            sessionStorage.setItem(backKey,JSON.stringify({where:location.pathname+location.search,y:main.scrollTop,ids,
                focus:e.target.closest('a[href^="/media/"]').pathname,slot:e.target.closest('.v-row')?.dataset.slot}));
        },true);
        const prev=JSON.parse(sessionStorage.getItem(backKey)||'null');
        if (!center && prev?.where === location.pathname+location.search && prev.y>0) {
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
    const origins={lexicon:'插画词典',title:'作品名对照',context:'同页作品语境',static:'内置词典',
        manual:'人工修正',reviewed:'人工复核',public_reference:'公开名称对照',model:'模型',llm:'已有译名',unchanged:'原名'};
    const displayTerm=(word,name)=>{
        const link=el('a',name||word,'v-link');
        link.href='/?q='+encodeURIComponent(/[\s:]/.test(word)?'"'+word.replaceAll('"','')+'"':word);
        return link;
    };
    function sourceRow(id,x,original,info){
        const row=el('div',undefined,'v-reading');
        const text=el('div');
        text.append(displayTerm(original));
        if(info.display) text.append(el('span',' → '),displayTerm(info.display));
        const reason=[info.status==='withdrawn'?'已撤回译名':origins[info.origin]||label(info.status)];
        if(info.reason==='unchanged_model' && info.status==='needs_review') reason.push('保留原词，译名待核');
        if(info.provider_support==='agrees')reason.push('来源译名一致');
        if(info.provider_support==='different')reason.push('外部译名另存，未采用');
        if(info.relation&&info.relation!=='none') reason.push(label(info.relation));
        text.append(el('small',reason.join(' · '),'v-muted'));
        const menu=el('details'), summary=el('summary','纠错','v-link');
        menu.append(summary);
        const field=el('input');field.type='text';field.placeholder='修正为简体中文';field.maxLength=80;
        field.setAttribute('aria-label','更正 '+original);menu.append(field);
        const result=el('small');result.setAttribute('role','status');
        for(const [action,title] of [['label','保存译名'],['withdraw','撤回译名'],['restore','恢复自动']]){
            const button=el('button',title,'v-action');
            button.type='button';
            button.onclick=async()=>{
                if(action==='label'&&!field.value.trim()) {field.focus();return;}
                button.disabled=true;
                try {
                    await get('media/'+id+'/correction',{method:'POST',headers:{'X-Violet-Intent':'daily','Content-Type':'application/json'},
                        body:JSON.stringify({edit:x.edit,action,original,display:field.value.trim()})});
                    result.textContent='已登记，仅更新此页。处理后刷新查看。';
                } catch(error) {
                    result.textContent=error.message==='403'?'请在本机开启管理模式。':error.message==='422'?'请填写有效中文。':'请检查同步状态并刷新。';
                } finally {button.disabled=false;}
            };
            menu.append(button);
        }
        menu.append(result);row.append(text,menu);
        return row;
    }
    function attribution(id,x,restore=false) {
        const action=el('button',restore?'重新核验此来源':'否决此来源','v-action');
        action.type='button';
        action.onclick=async()=>{
            if(!confirm(restore?'重新按现有证据核对这条来源？':'仅撤下本次补录的这条来源及其检索支持？')) return;
            action.disabled=true;
            try {
                await get('media/'+id+'/correction',{method:'POST',
                    headers:{'X-Violet-Intent':'daily','Content-Type':'application/json'},
                    body:JSON.stringify({edit:x.edit,action:restore?'restore_source':'deny_source',original:'pixiv'})});
                if(restore) action.textContent='已登记重新核验，刷新后查看';
                else await detail();
            } catch(error) {
                action.textContent=error.message==='403'?'需要管理模式':'状态已变，请刷新';
            }
        };
        return action;
    }
    const detail = async () => {
        const id=location.pathname.match(/^\/media\/(\d+)/)?.[1];
        if (!id || !proof) return;
        try {
            const a=await get('media/'+id);
            if (!a.items.length && !a.sources.length && !a.denied?.length) { proof.hidden=true; return; }
            proof.replaceChildren(el('h2','处理依据'));
            proof.hidden=false;
            const local=a.items.find(x=>x.stages.local==='ready')||a.items[0];
            if(local) proof.append(el('p','离线 · '+label(local.class_name)+'　'+label(local.stages.local)));
            if (local?.tags) proof.append(el('p',local.tags+' 个可用标签，'+(local.translated||0)+' 个已有中文。建议不确认身份。','v-muted'));
            for (const x of a.sources) {
                const heading=el('h3','Pixiv · '+x.work+' / p'+x.page,'v-subheading');
                proof.append(heading);
                if(x.legacy) proof.append(el('small','历史有效绑定 · 原记录只读，中文来自词典','v-muted'));
                if(x.supplement) proof.append(el('small','图库补录 · 按作品页核验','v-muted'),attribution(id,x));
                const wrap=el('div',undefined,'v-terms');
                const readings=x.readings||{};
                for (const t of x.terms) {
                    if((!x.legacy && t.kind==='translation')||Object.hasOwn(readings,t.label))continue;
                    const tag=el('a',undefined,'v-term');
                    tag.append(el('small',termKinds[t.kind]||'来源'),el('span',t.original?t.original+' · '+t.label:t.label));
                    tag.href='/?q='+encodeURIComponent(/[\s:]/.test(t.label)?'"'+t.label.replaceAll('"','')+'"':t.label);
                    wrap.append(tag);
                }
                proof.append(wrap);
                for(const [raw,info] of Object.entries(readings)) proof.append(sourceRow(id,x,raw,info));
            }
            for(const x of a.denied||[]) {
                proof.append(el('p','已否决 Pixiv · '+x.work+(x.page>=0?' / p'+x.page:''),'v-muted'),attribution(id,x,true));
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
    const filterNames=['all','round','new','duplicate','source','searchable','pending','translation','attention'];
    const requested=new URLSearchParams(location.search).get('kind');
    let kind=filterNames.includes(requested)?requested:'all';
    const offset=Number(new URLSearchParams(location.search).get('start'));
    let start=Number.isSafeInteger(offset)&&offset>=0&&offset<=1000000&&offset%24===0?offset:0, generation=0, latest=null, busy=false, refreshPending=false, activeRequest=0, lastList='';
    const enableLabels={pause:'暂停',resume:'继续',enable:'启用自动同步',disable:'关闭自动同步'};
    function renderStatus(x) {
        const t=x.totals;
        const running=x.enabled&&!x.paused;
        const bad=x.runtime!=='running' && running;
        const lib=x.library;
        const action=x.progress.action||'waiting';
        const waiting=lib?.inflight?'正在核实作品元数据':lib?.unchecked?'等待核对图库':
            lib?.queued?'图库来源待补录':t.queued?'等待入库':
            (lib?.held||lib?.review||t.attention||x.progress.scan?.cloud)?'等待新图或补充证据':state.waiting;
        const message=!x.enabled?state.disabled:x.paused?state.paused:
            x.runtime==='paused'?'正在恢复同步':bad?label(x.runtime):
            x.lanes.scan_only?'只检查，未派发':action==='waiting'?waiting:label(action);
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
        say('#v-time','上次扫描 '+ago(x.progress.scan_at)+'　·　上次日常处理 '+ago(x.progress.success)
            +(x.progress.library_at?'　·　上次核对来源 '+ago(x.progress.library_at):''));
        const metrics=[['来源版本',t.total,'all'],['本轮新增图片',t.added_round,'round'],['有来源',t.sources,'source'],
            ['可检索',t.searchable,'searchable'],['待补词',t.translating,'translation'],['需处理',t.attention,'attention']];
        const panel=one('#v-metrics');
        if (!panel.children.length) {
            for (const [name,,target] of metrics) {
                const btn=el('button'); btn.dataset.filter=target; btn.append(el('span',name),el('b','0')); panel.append(btn);
            }
        }
        metrics.forEach(([,count],i)=>panel.children[i].lastChild.textContent=amount(count));
        const coverage=x.coverage, cloud=x.cloud, scan=x.progress.scan||{};
        say('#v-coverage','本轮新增 '+amount(coverage.added)+' 张　·　中文 '+amount(coverage.chinese)
            +'　·　来源 '+amount(coverage.sources)+'　·　两者都有 '+amount(coverage.both)
            +'　·　有来源译名 '+amount(coverage.translated)+'　·　原词处理齐 '+amount(coverage.full_names)
            +'　·　适用步骤全齐 '+amount(coverage.complete));
        one('#v-library').hidden=!lib;
        if(lib) {
            say('#v-library-counts','全库 Pixiv 核对 '+amount(lib.checked)+' / '+amount(lib.total)
                +' 张　·　补录可查 '+amount(lib.searchable)+'　·　排队 '+amount(lib.queued)
                +'（在途 '+amount(lib.inflight)+'）　·　未查 '+amount(lib.unchecked));
            say('#v-library-terms','补录有译名 '+amount(lib.translated)+'，原词处理齐 '+amount(lib.full)
                +'，关联处理齐 '+amount(lib.relations)+'，译名待核 '+amount(lib.labels)
                +'。来源受限或待核 '+amount(lib.held+lib.review)+'，弱线索 '+amount(lib.weak)
                +'，未发现线索 '+amount(lib.no_hint)+'。各来源按图去重，处理状态可重叠。'
                +(running?' 新证据到达后自动重判。':' 已暂停，恢复后从断点继续。'));
        }
        const reasons=obj=>Object.entries(obj).map(([k,n])=>label(k)+' '+amount(n)).join(' · ');
        say('#v-remains','历次去重后 '+amount(t.pictures)+' 张。待处理按版本统计。'+reasons(x.issues));
        const done=t.added+t.duplicates;
        one('#v-progress').max=t.total||1;
        one('#v-progress').value=done;
        say('#v-eta','入库与去重 '+amount(done)+' / '+amount(t.total)+' 个来源版本　·　'+amount(t.queued)+' 待入库');
        const imp=!t.queued?(scan.cloud>0?'本地无排队，云端有 '+amount(scan.cloud)+' 个占位':'本地无待入库'):x.eta===null?'入库耗时待估算':'入库还需约 '+Math.ceil(x.eta/60)+' 分钟';
        const finish=!(lib?.queued||lib?.unchecked||lib?.held)&&t.complete===t.total&&!Object.keys(cloud.reasons).length&&!scan.unscanned&&!scan.needs_review?'适用步骤已完成':x.finish!=null?'全部还需约 '+Math.ceil(x.finish/60)+' 分钟':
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
            ['OpenAI 文本',o.paid && x.budget.verified?(running?'按需':'已暂停'):'已停用'],['待补词与判定',amount(x.terms)]]);
        const toggle=(id,on,a,b,disable=false)=>{
            const btn=one(id), [action,title]=on?a:b;
            btn.dataset.action=action;btn.textContent=title;btn.disabled=!x.enabled||disable;
        };
        toggle('#v-cloud',o.hydration,['cloud-off','停用按需下载'],['cloud-on','恢复按需下载'],!o.hydration&&!cloud.can_enable);
        toggle('#v-online',o.online,['source-off','停用来源请求'],['source-on','恢复来源请求']);
        toggle('#v-paid',o.paid,['paid-off','停用付费'],['paid-on','恢复付费'],!o.paid&&!x.budget.can_enable);
        facts(one('#v-hydration'),[
            ['授权',!cloud.authorized?'尚未启用':!o.hydration?'已停用':!running?'已暂停':cloud.mode==='running'?'已启用':'小批核验'],
            ['上次运行',ago(cloud.last_run)],['当前',label(x.progress.cloud_status)],
            ['尝试 / 入库 / 失败',[cloud.attempts,cloud.success,cloud.failed].map(amount).join(' / ')],
            ['24 小时预扣',(cloud.bytes/1e9).toFixed(3)+' / 32 GB'],
            ['24 小时次数',amount(cloud.total)+' / 7,000'],
            ['JFIF 本地 / 云端',amount(scan.jfif_local||0)+' / '+amount(scan.jfif_cloud||0)],
            ['HEIC 已排除',amount(scan.heic_excluded||0)],
            ['待核 / 未覆盖',amount(scan.needs_review)+' / '+amount(scan.unscanned)]]);
        say('#v-hint',(reasons(cloud.reasons)||'本次扫描没有可派发的下载。')+
            (scan.cloud_historical_gap||scan.cloud_exhausted||scan.cloud_identity_review?
                ' 云端暂未读到或身份待核。历史缺口 '+amount(scan.cloud_historical_gap||0)+'，次数已满 '+amount(scan.cloud_exhausted||0)
                +'，身份待核 '+amount(scan.cloud_identity_review||0)+'。版本变更、原件本机就绪或身份恢复后重新核对。':'')+
            (x.progress.cloud_status==='space_reserve'?' 请先检查磁盘余量。':x.progress.cloud_status==='access_denied'?' 请核实 iCloud 访问权限。':' 暂时离线和达到限额会自动等待。'));
        const terms=x.terms_by_reason||{};
        const canProcess=running&&!bad&&o.paid&&x.budget.verified&&x.budget.can_enable;
        const termText=Object.entries(terms).map(([key,count])=>{
            const name=key==='awaiting_budget'?(canProcess?'进入派发检查':'等待可用通道'):
                key==='ready'?'已有结果待应用':label(key);
            return name+' '+amount(count);
        }).join(' · ');
        say('#v-bill-message',(x.budget.verified?'按 VIOLET 本地项目账，月限 $200。北京时间与 UTC 取更紧余量。':'本地付费通道未就绪。')+
            ' '+(o.paid?label(x.budget.reason):'已停用 · '+label(x.budget.reason))+(termText?' · '+termText:''));
        const usd=n=>n===null?'未核实':'$'+(n/1000000).toFixed(4);
        const bill=el('dl');
        facts(bill,[['当月合计',x.budget.verified?usd(x.budget.months.beijing.gross):'未核实'],
            ['本地已结',usd(x.budget.local.settled)],['在途及未决',usd(x.budget.local.pending)],['剩余额度',usd(x.budget.remaining)]]);
        one('#v-budget').replaceChildren(bill);
        facts(one('#v-diagnostics'),[['部署',x.release],['云端占位',amount(x.progress.scan?.cloud)],['已去重',amount(t.duplicates)],
            ['非目标',amount(t.skipped)],['最早待办',ago(t.oldest)],['最近错误',x.progress.error||'无'],
            ['近 24 小时净积压',amount(t.today_seen-t.today_imported)+' 项'],['模型候选',x.budget.candidates.join(' · ')],['已付待写回',amount(x.budget.states?.pending||0)],['结果未知',amount(x.budget.states?.unknown||0)],['未采用',amount(x.budget.states?.rejected||0)],['正式文本',o.paid&&x.budget.verified&&Object.keys(x.budget.routes||{}).length?Object.values(x.budget.routes).join(' · '):'未启用']]);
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
            row.dataset.slot=v.label;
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
            trace.onclick=e=>{
                if(!e.target.closest('summary'))return;
                e.preventDefault();e.stopPropagation();trace.open=!trace.open;
            };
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
        const prev=JSON.parse(sessionStorage.getItem(backKey)||'null');
        const retain=document.activeElement?.closest('.v-row')?.dataset.slot;
        container.replaceChildren(fragment);
        if(prev?.where===location.pathname+location.search){
            const target=all('#v-list .v-row').find(a=>a.dataset.slot===prev.slot)||all('#v-list a').find(a=>a.pathname===prev.focus);
            requestAnimationFrame(()=>{
                main.scrollTop=prev.y||0;target?.focus({preventScroll:true});
                sessionStorage.removeItem(backKey);
            });
        }else if(retain) all('#v-list .v-row').find(a=>a.dataset.slot===retain)?.focus({preventScroll:true});
    }
    async function refresh(force=false) {
        if (busy) {
            // A control change can finish before the previous status request.
            if (force) refreshPending=true;
            return;
        }
        if (!force && document.hidden) return;
        busy=true;
        try {
            const x=await get('status'+(center?'?more=true':''));
            if (!x.installed) {
                if (center) {say('#v-state','此版本未配置日常同步'); statusMessage('可在管理工具中检查已有的手动同步。');}
                return;
            }
            if (refreshPending) return;
            statusMessage('');
            renderStatus(x);
            if(center && !one('#v-list details[open]')) await list();
        } catch {
            statusMessage('暂时无法获取同步状态。请确认服务和登录状态。',true);
            all('[data-daily-brief]').forEach(a=>{a.hidden=false; a.textContent='同步状态未知 →';});
        } finally {
            busy=false;
            if (refreshPending) {
                refreshPending=false;
                refresh(true);
            }
        }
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
                    history.replaceState(null,'','/daily?kind='+kind+'&start='+start);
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
