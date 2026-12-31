"""The established AI Daily magazine layout, shared by edited and fallback editions."""
import html
from datetime import datetime
import re
from urllib.parse import urlsplit
from reader_picks import LENSES, top_picks
from pathlib import Path
from publication_time import local_time, date_label, masthead, source_date

E=lambda x: html.escape(str(x),quote=True)

def coverage(items, status, lang):
    labels = []
    for kind, en, zh in [('news', 'News', '新闻'), ('youtube', 'Videos', '视频')]:
        count = sum(row['kind'] == kind for row in items)
        state = status.get(kind)
        label = f'{en} {count}' if lang == 'en' else f'{zh} {count} 条'
        if state != 'ok':
            if state == 'partial':
                label += ' (partial)' if lang == 'en' else '（部分来源失败）'
            else:
                label += ' (unavailable)' if lang == 'en' else '（采集不可用）'
        labels.append(label)
    total = len({row['source'] for row in items})
    labels.append((f'From {total} source' + ('s' if total != 1 else '')) if lang == 'en' else f'收录自 {total} 个来源')
    return ' · '.join(labels)


def reading_list(picks, editorial, key):
    if not picks:
        return ''
    cn = key == 'zh'
    heading = ('今日必读' if cn else 'Today’s picks') + f' · Top {len(picks)}'
    why = '为什么值得看' if cn else 'Why it matters'
    rows = []
    for n, item in enumerate(picks, 1):
        info = editorial['items'][item['url']]
        label = LENSES[info['lens']][int(cn)]
        kind = ('视频 · 仅标题' if cn else 'Video · title only') if item['kind']=='youtube' else ('新闻' if cn else 'News')
        rows.append(f"""<li><div class="pick-meta"><b>0{n}</b>{label} · {kind}</div>
<h3><a href="{E(item['url'])}">{E(info['title_'+key])}</a></h3>
<p>{E(info['why_'+key])}</p><small>{E(item['source'])}</small></li>""")
    return f"""<details class="picks"><summary><h2>{heading}<span>{why}</span></h2></summary>
<ol>{''.join(rows)}</ol></details>"""


def reader_date(item, lang):
    text = source_date(item)
    if lang == 'cn':
        months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
        match = re.fullmatch(r'([A-Z][a-z]{2}) (\d+), (.+)', text)
        if match and match[1] in months:
            day = f'{months.index(match[1])+1}月{int(match[2])}日'
            return f'{match[3]}年{day}' if match[3].isdigit() else f'{day} {match[3]}'
    return text


def check_note(checked, status, lang):
    entries = []
    for kind, en, zh in [('news', 'News', '新闻'), ('youtube', 'YouTube', 'YouTube')]:
        if kind in checked:
            stamp = local_time(datetime.fromisoformat(checked[kind]))
            state = status.get(kind)
            if lang == 'en':
                entries.append(f'{en} ({E(state)}) {stamp:%b %d, %H:%M %Z}')
            else:
                label = {'ok':'正常','partial':'部分来源失败'}.get(state,'采集不可用')
                entries.append(f'{zh}（{label}）{stamp.month}月{stamp.day}日 {stamp:%H:%M %Z}')
    if not entries:
        return ''
    label = 'Last checked' if lang=='en' else '最近采集'
    return '<p class="source-check">'+label+' · '+' · '.join(entries)+'</p>'


def source_tables(reports, lang):
    if not reports or not any(reports.values()):
        return ''
    cn = lang == 'cn'
    labels = {'ok':'正常','failed':'失败','partial':'部分成功'} if cn else {
        'ok':'OK','failed':'Failed','partial':'Partial'}
    columns = ('来源','状态','抓取','最近检查') if cn else ('Source','Status','Found','Last check')
    header = ''.join(f'<th scope="col">{col}</th>' for col in columns)
    note = ('抓取数是本次时间窗口内、去重和选稿前的条数。0 表示没有新内容，— 表示未能取得结果。时间为美西时间。'
            if cn else 'Counts cover the collection window before deduplication and selection. Zero means no new items. A dash means no result. All times are Pacific.')
    tables = []
    for kind, title in [('news','新闻' if cn else 'News'), ('youtube','YouTube')]:
        records = reports.get(kind, [])
        if not records:
            continue
        rows = []
        for r in sorted(records, key=lambda x: (x['status']=='ok',not x['fallback'],x['name'].casefold())):
            state = r['status']
            stamp = local_time(datetime.fromisoformat(r['checked_at']))
            count = '—' if r['count'] is None else str(r['count'])
            route = ''
            if r['fallback']:
                badge = '备用源' if cn else 'Fallback'
                primary, alternate = urlsplit(r['primary']), urlsplit(r['endpoint'])
                def address(parts):
                    if primary.hostname == alternate.hostname:
                        return parts.path or '/'
                    return (parts.hostname or '').removeprefix('www.')
                route = f'<span class="backup">{badge}</span><small>{E(address(primary))} → {E(address(alternate))}</small>'
            date = f'{stamp.month}月{stamp.day}日' if cn else stamp.strftime('%b %d')
            rows.append(f"""<tr class="feed-{state}"><th scope="row">{E(r['name'])}{route}</th>
<td><span>{labels[state]}</span></td><td>{count}</td>
<td><time datetime="{stamp.isoformat()}">{date}<br>{stamp:%H:%M %Z}</time></td></tr>""")
        success = sum(r['status']=='ok' for r in records)
        caption = f'{title} · {success}/{len(records)} ' + ('正常' if cn else 'OK')
        tables.append(f'<table class="feed-table"><caption>{caption}</caption><thead><tr>{header}</tr></thead><tbody>{"".join(rows)}</tbody></table>')
    return f'<p class="feed-guide">{note}</p><div class="feed-grid">{"".join(tables)}</div>'


def render(items,status,day,now,editorial=None,checked=None,reports=None):
    css=Path(__file__).with_name('rationalist.css').read_text()
    date_en=date_label(now)
    display_day=local_time(now).strftime('%Y-%m-%d')
    mode='edited' if editorial else 'source-list'
    groups=[('spotlight',[i for i in items if i['kind']=='news']),('youtube',[i for i in items if i['kind']=='youtube'])]
    for name,group in groups:
        priority=(editorial or {}).get(name+'_url')
        if priority: group.sort(key=lambda i: i['url']!=priority)
    nav=''.join(f'<a class="sec-toggle{" on" if n==0 else ""}" id="sec-{name}" data-section="{name}" href="#sec-anchor-{name}-en">{"News Picks" if name=="spotlight" else "YouTube Picks"}</a>' for n,(name,_) in enumerate(groups))
    picks=top_picks(items,editorial)
    panels=[]
    for lang in ['en','cn']:
        key='zh' if lang=='cn' else 'en'
        fallback=not editorial
        note=((editorial or {}).get('coverage_'+key,'') if not fallback else ('The editorial model was unavailable. This edition lists dated original titles and links without generated summaries or analysis; titles remain in their source language.' if lang=='en' else '编辑模型暂不可用。本期仅收录带日期的原始标题与链接，不生成摘要或分析，标题保留来源语言。'))
        note+=' '+('Issue and video times use Pacific Time (PST/PDT). Date-only news labels retain their recorded dates.' if lang=='en' else '发布与视频时间采用美西时间（PST/PDT）；仅有日期的新闻保留已记录日期，不推算具体时刻。')
        if (editorial or {}).get('covers'):
            note+=' '+('AI illustrations depict the lead topics.' if lang=='en' else '栏目插画由 AI 根据头条主题生成。')
        else:
            note+=' '+('Decorative illustrations are reused from the archive.' if lang=='en' else '装饰插画沿用存档图片。')
        compact=coverage(items,status,lang)
        mode_label=('<span class="source-mode">'+('Source-list edition' if lang=='en' else '来源清单版')+'</span>') if fallback else ''
        sections=[]
        for name,group in groups:
            youtube=name=='youtube'
            title=('YouTube Picks' if youtube else 'News Picks') if lang=='en' else ('YouTube 精选' if youtube else '新闻精选')
            count = (f'{len(group)} 条' if lang=='cn' else
                     str(len(group)) + (' video' if youtube else ' article') + ('s' if len(group)>1 else ''))
            context = ''
            if not group:
                label = status.get('youtube' if youtube else 'news')
                if label == 'ok':
                    message = ('No new items in this edition.' if lang=='en' else '本期暂无新内容。')
                else:
                    message = ('Feed coverage is incomplete. No items to show.' if lang=='en' else '部分来源暂时不可用，本期暂无收录。')
                sections.append(f'''<section class="art-sec sec-{name}" id="sec-anchor-{name}-{lang}"><div class="sec"><span class="sec-dot" style="background:var(--{'gold' if youtube else 'blue'})"></span><h2 style="font:inherit">{title}</h2><span class="sec-rule"></span></div><p class="empty-note">{message}</p></section>''')
                continue
            if youtube:
                limit = ('Based on titles only. No transcripts reviewed. Claims are the creators’ own.'
                         if lang=='en' else '仅依据视频标题选取，未核对字幕。标题中的观点与数字来自作者。')
                context = f'<p class="video-note">{limit}</p>'
            cards=[]
            for n,item in enumerate(group):
                override=(editorial or {}).get('items',{}).get(item['url'],{})
                t=override.get('title_'+key,item['title'])
                summary=override.get('summary_'+key,'')
                if youtube:
                    if (editorial or {}).get('video_format') != 'question':
                        summary = ''
                    elif summary:
                        summary = ('Check while watching · ' if lang=='en' else '观看时留意 · ') + summary
                impact = ''
                if override.get('why_'+key):
                    label = '为什么值得看' if key=='zh' else 'Why it matters'
                    impact = f'<details class="impact"><summary>{label}</summary><p>{E(override["why_"+key])}</p></details>'
                action=('Watch' if youtube else 'Read more') if lang=='en' else ('观看' if youtube else '阅读全文')
                tag=('Title only' if youtube else 'Article') if lang=='en' else ('仅标题' if youtube else '文章')
                source=('Source' if lang=='en' else '来源')
                if item['url'] in (editorial or {}).get('afternoon_urls', []):
                    source = ('Afternoon update · ' if lang=='en' else '下午新增 · ') + source
                if n==0:
                    cards.append(f'''<div class="spot-hero {'h-dk' if youtube else 'h-lt'}">
<img class="hero-img" src="{E((editorial or {}).get('covers',{}).get(name,'youtubepicks.jpg'))}" alt="" width="1536" height="1024">
<div class="hero-cap"><h3 class="hero-t"><a href="{E(item['url'])}">{E(t)}</a></h3>
<div class="hero-by">{source} <b>{E(item['source'])}</b></div>
{('<p class="hero-sum">'+E(summary)+'</p>') if summary else ''}
{impact}<div class="hero-more"><a href="{E(item['url'])}" aria-label="{action} · {E(t)}">{action} <span>&rarr;</span></a></div></div>
<div class="hero-foot"><span class="hero-tag-cell">{E(reader_date(item,lang))}</span><span class="hero-tag-cell">{tag}</span></div></div>''')
                else:
                    cards.append(f'''<article class="si"><div class="si-body">
<h3 class="si-title"><a href="{E(item['url'])}">{E(t)}</a></h3>
<div class="si-by">{source} <b>{E(item['source'])}</b></div>
{('<p class="si-sum">'+E(summary)+'</p>') if summary else ''}
{impact}<div class="si-more"><a href="{E(item['url'])}" aria-label="{action} · {E(t)}">{action} &rarr;</a></div></div>
<div class="si-foot"><span class="si-tag">{E(reader_date(item,lang))}</span><span class="si-fill"></span></div></article>''')
            sections.append(f'''<section class="art-sec sec-{name}" id="sec-anchor-{name}-{lang}"><div class="sec"><span class="sec-dot" style="background:var(--{'gold' if youtube else 'blue'})"></span><h2 style="font:inherit">{title}</h2><span class="sec-rule"></span><span class="section-count">{count}</span></div>{context}<div class="spot">{cards[0]}<div class="spot-r">{''.join(cards[1:])}</div></div></section>''')
        panels.append(f'''<div class="panel{' on' if lang=='en' else ''}" id="panel-{lang}" lang="{'zh-CN' if lang=='cn' else 'en'}"><div class="wrap">
<div class="issue-tools"><details class="coverage-details"><summary>{mode_label}<span>{compact}</span><span class="details-label">{'Coverage notes' if lang=='en' else '来源说明'}</span></summary>{source_tables(reports,lang) or check_note(checked or {},status,lang)}<p>{E(note)}</p></details>
{reading_list(picks,editorial,key)}</div>{''.join(sections)}</div></div>''')
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>AI Daily — {date_en}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Spectral:ital,wght@0,400;0,600;1,400&family=JetBrains+Mono:wght@300;500&display=swap" rel="stylesheet"><style>{css}</style></head>
<body data-edition-mode="{mode}" data-display-day="{display_day}" data-display-timezone="America/Los_Angeles"><div class="site-header"><header class="masthead"><div class="wrap"><div class="mh"><div><div class="mh-eye">Daily Intelligence</div><h1 class="mh-name">AI Daily</h1></div><div class="mh-date">{masthead(now)}</div></div></div><hr class="mh-rule"></header>
<div class="wrap"><nav class="nav-bar" aria-label="Sections and language"><div class="sec-toggles">{nav}</div><div class="lang-toggles"><button class="tab on" id="tab-en" data-lang="en" aria-pressed="true">English</button><button class="tab" id="tab-cn" data-lang="cn" aria-pressed="false">中文</button></div></nav></div></div>
<main>{''.join(panels)}</main><footer class="footer"><div class="wrap"><div class="fi"><span class="f-brand">AI Daily</span><span class="f-credit"><a href="ARCHIVE_LINK">往期存档 / Archive</a> · {date_en} · {len(items)} items<br>Adapted from <a href="https://github.com/jazzleg66/AI-Daily">AI-Daily</a> · <a href="https://jialecharloote.github.io/">Charlotte Zhou</a></span></div></div></footer>
<script>
const names={{spotlight:['News Picks','新闻精选'],youtube:['YouTube Picks','YouTube 精选']}};
let currentLang='en';
function updateActiveNav(){{
  const links=[...document.querySelectorAll('[data-section]')];
  let active=links[0].dataset.section;
  for(const link of links){{
    const el=document.getElementById('sec-anchor-'+link.dataset.section+'-'+currentLang);
    if(el.getBoundingClientRect().top<=parseFloat(getComputedStyle(el).scrollMarginTop)+2) active=link.dataset.section;
  }}
  if(scrollY>0 && scrollY+innerHeight>=document.documentElement.scrollHeight-2) active=links.at(-1).dataset.section;
  links.forEach(a=>{{
    const selected=a.dataset.section===active;
    a.classList.toggle('on',selected);
    if(selected) a.setAttribute('aria-current','location'); else a.removeAttribute('aria-current');
  }});
}}
window.addEventListener('resize',updateActiveNav);
document.addEventListener('toggle',updateActiveNav,true);
function setLanguage(lang){{
  currentLang=lang;
  const chinese=lang==='cn';
  document.documentElement.lang=chinese?'zh-CN':'en';
  document.querySelectorAll('[data-lang]').forEach(b=>{{
    b.classList.toggle('on',b.dataset.lang===lang);
    b.setAttribute('aria-pressed',String(b.dataset.lang===lang));
  }});
  document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('on',p.id==='panel-'+lang));
  document.querySelectorAll('[data-section]').forEach(a=>{{
    a.href='#sec-anchor-'+a.dataset.section+'-'+lang;
    a.textContent=names[a.dataset.section][Number(chinese)];
  }});
  updateActiveNav();
}}
function restoreLanguage(){{
  const anchor=document.getElementById(location.hash.slice(1));
  if(anchor?.classList.contains('art-sec')){{
    setLanguage(anchor.id.endsWith('-cn')?'cn':'en');
    anchor.scrollIntoView({{behavior:'instant'}});
    return;
  }}
  try{{if(localStorage.getItem('ai-daily-language')==='cn')setLanguage('cn');}}catch{{}}
}}
document.querySelectorAll('[data-lang]').forEach(button=>button.addEventListener('click',()=>{{
  const section=document.querySelector('[data-section].on')?.dataset.section;
  const top=section && document.getElementById('sec-anchor-'+section+'-'+currentLang).getBoundingClientRect().top;
  setLanguage(button.dataset.lang);
  try{{localStorage.setItem('ai-daily-language',currentLang);}}catch{{}}
  if(section && (location.hash.startsWith('#sec-anchor-') || top<0)){{
    const id='sec-anchor-'+section+'-'+currentLang;
    history.replaceState(null,'','#'+id);
    document.getElementById(id).scrollIntoView({{behavior:'instant'}});
  }}
}}));
restoreLanguage();
window.addEventListener('hashchange',restoreLanguage);
window.addEventListener('scroll',updateActiveNav,{{passive:true}});window.addEventListener('load',updateActiveNav);
</script></body></html>'''
