"""The established AI Daily magazine layout, shared by edited and fallback editions."""
import html
from pathlib import Path
from publication_time import local_time, date_label, masthead, source_date

E=lambda x: html.escape(str(x),quote=True)

def render(items,status,day,now,editorial=None):
    css=Path(__file__).with_name('rationalist.css').read_text()
    date_en=date_label(now)
    display_day=local_time(now).strftime('%Y-%m-%d')
    mode='edited' if editorial else 'source-list'
    groups=[('spotlight',[i for i in items if i['kind']=='news']),('youtube',[i for i in items if i['kind']=='youtube'])]
    groups=[(name,group) for name,group in groups if group]
    for name,group in groups:
        priority=(editorial or {}).get(name+'_url')
        if priority: group.sort(key=lambda i: i['url']!=priority)
    nav=''.join(f'<a class="sec-toggle{" on" if n==0 else ""}" id="sec-{name}" data-section="{name}" href="#sec-anchor-{name}-en">{"Spotlight" if name=="spotlight" else "YouTube Picks"}</a>' for n,(name,_) in enumerate(groups))
    panels=[]
    for lang in ['en','cn']:
        key='zh' if lang=='cn' else 'en'
        fallback=not editorial
        note=((editorial or {}).get('coverage_'+key,'') if not fallback else ('The editorial model was unavailable. This edition lists dated original titles and links without generated summaries or analysis; titles remain in their source language.' if lang=='en' else '编辑模型暂不可用。本期仅收录带日期的原始标题与链接，不生成摘要或分析，标题保留来源语言。'))
        note+=' '+('Videos are title-only; transcripts were not reviewed.' if lang=='en' else '视频仅依据标题收录，未审核字幕。')
        note+=' '+('Issue and video times use Pacific Time (PST/PDT). Date-only news labels retain their recorded dates.' if lang=='en' else '发布与视频时间采用美西时间（PST/PDT）；仅有日期的新闻保留已记录日期，不推算具体时刻。')
        if (editorial or {}).get('covers'):
            note+=' '+('Each section has its own AI-generated editorial illustration based on its lead story; illustrations are not documentary images.' if lang=='en' else '两个栏目各有基于头条主题的 AI 编辑插画，并非新闻现场图片。')
        else:
            note+=' '+('Decorative illustrations are reused from the archive.' if lang=='en' else '装饰插画沿用存档图片。')
        state=' · '.join(f'{k}: {v}' for k,v in status.items())
        compact=(f'{len(items)} sources · News {status.get("news","unknown")} · X not included' if lang=='en' else f'{len(items)} 条来源 · 新闻采集{"不完整" if status.get("news")!="ok" else "正常"} · 本期无 X 内容')
        mode_label=('<span class="source-mode">'+('Source-list edition' if lang=='en' else '来源清单版')+'</span>') if fallback else ''
        sections=[]
        for name,group in groups:
            youtube=name=='youtube'
            title=('YouTube Picks' if youtube else 'Spotlight') if lang=='en' else ('YouTube 精选' if youtube else '今日焦点')
            cards=[]
            for n,item in enumerate(group):
                override=(editorial or {}).get('items',{}).get(item['url'],{})
                t=override.get('title_'+key,item['title'])
                summary=override.get('summary_'+key,'')
                action=('Watch' if youtube else 'Read more') if lang=='en' else ('观看' if youtube else '阅读全文')
                tag=('Title only' if youtube else 'Source link') if lang=='en' else ('仅标题' if youtube else '原始来源')
                source=('Source' if lang=='en' else '来源')
                if n==0:
                    cards.append(f'''<div class="spot-hero {'h-dk' if youtube else 'h-lt'}">
<img class="hero-img" src="{E((editorial or {}).get('covers',{}).get(name,'youtubepicks.jpg'))}" alt="" width="1536" height="1024">
<div class="hero-cap"><h3 class="hero-t"><a href="{E(item['url'])}">{E(t)}</a></h3>
<div class="hero-by">{source} <b>{E(item['source'])}</b></div>
{('<p class="hero-sum">'+E(summary)+'</p>') if summary else ''}
<div class="hero-more"><a href="{E(item['url'])}">{action} <span>&rarr;</span></a></div></div>
<div class="hero-foot"><span class="hero-tag-cell">{E(source_date(item))}</span><span class="hero-tag-cell">{tag}</span></div></div>''')
                else:
                    cards.append(f'''<article class="si"><div class="si-body">
<h3 class="si-title"><a href="{E(item['url'])}">{E(t)}</a></h3>
<div class="si-by">{source} <b>{E(item['source'])}</b></div>
{('<p class="si-sum">'+E(summary)+'</p>') if summary else ''}
<div class="si-more"><a href="{E(item['url'])}">{action} &rarr;</a></div></div>
<div class="si-foot"><span class="si-tag">{E(source_date(item))}</span><span class="si-fill"></span></div></article>''')
            sections.append(f'''<section class="art-sec sec-{name}" id="sec-anchor-{name}-{lang}"><div class="sec"><span class="sec-dot" style="background:var(--{'gold' if youtube else 'blue'})"></span><h2 style="font:inherit">{title}</h2><span class="sec-rule"></span><span style="font-size:10px">{len(group)} {'videos' if youtube else 'articles'}</span></div><div class="spot">{cards[0]}<div class="spot-r">{''.join(cards[1:])}</div></div></section>''')
        panels.append(f'''<div class="panel{' on' if lang=='en' else ''}" id="panel-{lang}" lang="{'zh-CN' if lang=='cn' else 'en'}"><div class="wrap">
<details class="coverage-details"><summary>{mode_label}<span>{compact}</span><span class="details-label">{'Coverage notes' if lang=='en' else '来源说明'} &darr;</span></summary><p>{E(note)}</p><p>{E(state)}</p></details>
{''.join(sections)}</div></div>''')
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>AI Daily — {date_en}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Spectral:ital,wght@0,400;0,600;1,400&family=JetBrains+Mono:wght@300;500&display=swap" rel="stylesheet"><style>{css}</style></head>
<body data-edition-mode="{mode}" data-display-day="{display_day}" data-display-timezone="America/Los_Angeles"><div class="site-header"><header class="masthead"><div class="wrap"><div class="mh"><div><div class="mh-eye">Daily Intelligence</div><h1 class="mh-name">AI Daily</h1></div><div class="mh-date">{masthead(now)}</div></div></div><hr class="mh-rule"></header>
<div class="wrap"><nav class="nav-bar" aria-label="Sections and language"><div class="sec-toggles">{nav}</div><div class="lang-toggles"><button class="tab on" id="tab-en" data-lang="en" aria-pressed="true">English</button><button class="tab" id="tab-cn" data-lang="cn" aria-pressed="false">中文</button></div></nav></div></div>
<main>{''.join(panels)}</main><footer class="footer"><div class="wrap"><div class="fi"><span class="f-brand">AI Daily</span><span class="f-credit"><a href="ARCHIVE_LINK">往期存档 / Archive</a> · {date_en} · {len(items)} sources<br>Adapted from <a href="https://github.com/jazzleg66/AI-Daily">AI-Daily</a> · <a href="https://jialecharloote.github.io/">Charlotte Zhou</a></span></div></div></footer>
<script>
let currentLang='en';
function updateActiveNav(){{const links=[...document.querySelectorAll('[data-section]')];let active=links[0]?.dataset.section;const threshold=document.querySelector('.site-header').offsetHeight+24;links.forEach(a=>{{const el=document.getElementById('sec-anchor-'+a.dataset.section+'-'+currentLang);if(el&&el.getBoundingClientRect().top<=threshold)active=a.dataset.section;}});links.forEach(a=>a.classList.toggle('on',a.dataset.section===active));}}
document.querySelectorAll('[data-lang]').forEach(button=>button.addEventListener('click',()=>{{currentLang=button.dataset.lang;document.querySelectorAll('[data-lang]').forEach(b=>{{b.classList.toggle('on',b===button);b.setAttribute('aria-pressed',String(b===button));}});document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('on',p.id==='panel-'+currentLang));document.querySelectorAll('[data-section]').forEach(a=>a.href='#sec-anchor-'+a.dataset.section+'-'+currentLang);document.documentElement.lang=currentLang==='cn'?'zh-CN':'en';updateActiveNav();}}));
window.addEventListener('scroll',updateActiveNav,{{passive:true}});window.addEventListener('load',updateActiveNav);
</script></body></html>'''
