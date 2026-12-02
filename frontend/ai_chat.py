"""Floating native Streamlit chat; model work runs outside the UI script thread."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from html import escape
from math import ceil
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import streamlit as st

from frontend.api_client import DashboardApiError
from frontend.notifications import notify_error
from frontend.chat_history import sync_history
from frontend.chat_actions import applied_comparison, applied_view, execute_action
from backend.app.domain.ui_actions import UIAction,VIEW_LABELS
from frontend.components.charts import variable_label
from frontend.components.weather_pet import PET_CSS, themed_pet_art

SUGGESTIONS = ['Kho đang có những bộ dữ liệu nào?', 'Làm sao vẽ biểu đồ?', 'Ứng dụng hỗ trợ hỏi những gì?']
CSS_PATH = Path(__file__).with_name('components').joinpath('ai_chat.css')
LINES_PATH = CSS_PATH.with_name('era_launcher_lines.js')
STREAM_PAUSE = 0.04
STREAM_MAX_CHUNKS = 90
REPLY_PARTS = re.compile(
    r'^[ \t]*\|[^\n]*(?:\n[ \t]*\|[ \t:|\-\r]+(?=\n|$))?\n?'
    r'|[^\S\n]*\S+[^\S\n]*|\n|[^\S\n]+',
    re.MULTILINE,
)


@st.cache_resource(max_entries=1, show_spinner=False)
def _launcher_assets(css_modified, lines_modified):
    return ('<style>'+CSS_PATH.read_text(encoding='utf-8')+PET_CSS+'</style>'
            '<script>'+LINES_PATH.read_text(encoding='utf-8')+'</script>')


@st.cache_resource
def _workers():
    return ThreadPoolExecutor(max_workers=2, thread_name_prefix='era5-chat')


@st.cache_data(ttl=15, max_entries=4, show_spinner=False, scope='session')
def _read_agent_quota(base_url, access_token, _api):
    try:
        return _api.agent_status()
    except Exception:
        return None


def _quota_info(api):
    access_token = getattr(api, 'access_token', None)
    if not access_token or not hasattr(api, 'agent_status') or not hasattr(api, 'base_url'):
        return 'Trợ lý khí tượng', None
    info = _read_agent_quota(api.base_url, access_token, api)
    if not isinstance(info, dict):
        return 'Trợ lý khí tượng', None
    if info.get('era_enabled') is False:
        return 'Đang tạm tắt để bảo trì', dict(
            headline='Trợ lý ERA đang tạm tắt',
            detail='Quản trị viên đang tạm tắt ERA để bảo trì.',
            ratio=0.0,
            model=info.get('model'),
        )
    limit = info.get('hourly_limit')
    remaining = info.get('hourly_remaining')
    if remaining is not None and isinstance(limit, int) and limit > 0:
        reset_at = info.get('hourly_reset_at')
        if isinstance(reset_at, (int, float)):
            vn = timezone(timedelta(hours=7))
            reset_dt = datetime.fromtimestamp(reset_at, vn)
            mins = max(1, ceil((reset_at - datetime.now(timezone.utc).timestamp()) / 60))
            reset_text = f'Phục hồi lượt lúc {reset_dt:%H:%M} (còn {mins} phút)'
        else:
            reset_text = 'Đầy hạn mức · 1 giờ trượt'
        label = 'Trợ lý khí tượng' if remaining > 0 else f'Hết lượt (0/{limit})'
        return label, dict(
            headline=f'Còn {remaining}/{limit} lượt hỏi',
            detail=reset_text,
            ratio=max(0.0, min(1.0, remaining / limit)),
            model=info.get('model'),
        )
    if info.get('hourly_unlimited'):
        return 'Trợ lý khí tượng', dict(
            headline='Không giới hạn lượt hỏi',
            detail='Tài khoản của bạn không bị giới hạn theo giờ.',
            ratio=1.0,
            model=info.get('model'),
        )
    return 'Trợ lý khí tượng', None


def _toggle():
    st.session_state['ai_chat_open'] = not st.session_state.get('ai_chat_open', False)
    if st.session_state['ai_chat_open']:
        st.session_state['ai_chat_unread'] = False


def _close():
    # Closing is idempotent, including when a preceding widget rerun is pending.
    st.session_state['ai_chat_open']=False


def _toggle_expand():
    st.session_state['ai_chat_expanded'] = not st.session_state.get('ai_chat_expanded', False)


def contextual_quick_prompts(context, selected_name=None, comparison=None):
    """Return short (label, prompt) quick-action pairs tailored to the active view."""
    if comparison:
        return [
            ('Phân tích so sánh A & B', 'Phân tích và nhận xét đối chiếu hai bộ dữ liệu A và B đang so sánh.'),
            ('Đối chiếu cực trị & độ phủ', 'So sánh cực trị và kiểm tra độ phủ của hai bộ dữ liệu đang xem.'),
        ]
    if context and context.get('parameters'):
        return [
            ('Phân tích bộ đang xem', 'Phân tích chuyên gia biểu đồ đang xem. Tìm đặc điểm nổi bật và kiểm tra độ phủ.'),
            ('Tìm cực trị', 'Tìm các mốc cực trị (cao nhất, thấp nhất hoặc mưa lớn nhất) trong bộ dữ liệu đang xem.'),
            ('Kiểm tra dữ liệu thiếu', 'Kiểm tra chất lượng, độ phủ và các khoảng giờ còn thiếu của bộ dữ liệu đang xem.'),
        ]
    if selected_name:
        return [
            ('Tóm tắt bộ đã chọn', f'Tóm tắt tổng quan và độ phủ của bộ dữ liệu {selected_name}.'),
            ('Kiểm tra cảnh báo', f'Kiểm tra các cảnh báo chất lượng của bộ dữ liệu {selected_name}.'),
        ]
    return [
        ('Tóm tắt kho dữ liệu', 'Kho đang có những bộ dữ liệu nào?'),
        ('Hướng dẫn vẽ biểu đồ', 'Làm sao vẽ biểu đồ?'),
        ('ERA giúp được gì?', 'Ứng dụng hỗ trợ hỏi những gì?'),
    ]


def format_chat_export(messages):
    """Format chat messages into a clean Markdown document for report use."""
    lines = ['# Hội thoại với Trợ lý ERA', '']
    for msg in messages:
        speaker = 'Người dùng' if msg.get('role') == 'user' else 'Trợ lý ERA'
        content = (msg.get('content') or '').strip()
        lines.append(f'## {speaker}')
        lines.append(content)
        lines.append('')
    return '\n'.join(lines).strip() + '\n'


def _select(cid,name='Bộ đang xem'):
    st.session_state['ai_chat_selected'] = cid
    st.session_state['ai_chat_selected_name'] = name


def _choose_and_continue(api,cid,name,index):
    if st.session_state.get('ai_chat_pending'):
        return
    _select(cid,name)
    earlier=st.session_state['ai_chat_messages'][:index]
    previous=next((m['content'] for m in reversed(earlier) if m['role']=='user'),'Hãy cho biết bộ này có gì.')
    _submit(api,('Với bộ vừa chọn, '+previous)[:2000])


def _unselect():
    st.session_state.pop('ai_chat_selected',None)
    st.session_state.pop('ai_chat_selected_name',None)


def _submit_input(api):
    _submit(api,st.session_state.get('ai_chat_input',''))


def _clear():
    if st.session_state.get('ai_chat_pending'):
        return
    st.session_state['ai_chat_messages'] = []
    st.session_state['ai_chat_unread'] = False
    # Every explicit reset gets a new revision, even if an older empty save was
    # acknowledged while a more recent answer was still being saved in the browser.
    st.session_state['ai_chat_reset_token']=uuid4().hex
    st.session_state.pop('ai_chat_history_ack',None)
    st.session_state.pop('ai_chat_visible_limit',None)
    st.session_state.pop('ai_chat_history_blocked',None)
    st.session_state.pop('ai_chat_history_error',None)
    st.session_state.pop('ai_chat_action_error',None)
    for key in list(st.session_state):
        if key.startswith('era_collect_'):
            del st.session_state[key]
    _unselect()


def _chart(api,cid,index):
    execute_action(api,UIAction(type='open_chart',collection_id=cid).model_dump(mode='json'),index)


def _show_older():
    st.session_state['ai_chat_visible_limit']=st.session_state.get('ai_chat_visible_limit',40)+40


def _run_comparison_chat(api, payload, fallback):
    try:
        return api.agent_chat(payload)
    except DashboardApiError as exc:
        if exc.status_code == 422 and fallback:
            return fallback
        raise


def _submit(api, text):
    if (not st.session_state.get('ai_chat_history_loaded') or not isinstance(text,str)
            or not text.strip() or len(text)>2000 or st.session_state.get('ai_chat_pending')):
        return
    messages = st.session_state['ai_chat_messages']
    history = [dict(role=m['role'],content=m['content'][:2000]) for m in messages[-8:]]
    context=applied_view(st.session_state,st.query_params)
    comparison=applied_comparison(st.session_state)
    payload = dict(message=text.strip(),history=history,view_context=context,
                   selected_collection_id=st.session_state.get('ai_chat_selected') or (context['collection_id'] if context else None))
    if comparison:
        payload['comparison_context'] = comparison['context']
    messages.append(dict(role='user',content=text.strip()))
    # Preserve history until the user clears it; only the model context is bounded.
    st.session_state['ai_chat_messages'] = messages
    if comparison and comparison.get('fallback_result'):
        job = _workers().submit(_run_comparison_chat, api, payload, comparison['fallback_result'])
    else:
        job = _workers().submit(api.agent_chat, payload)
    st.session_state['ai_chat_pending'] = (job, monotonic())


def _collect():
    pending = st.session_state.get('ai_chat_pending')
    if not pending or not pending[0].done():
        return
    st.session_state.pop('ai_chat_pending',None)
    try:
        result = pending[0].result()
    except DashboardApiError:
        result = dict(answer='Chưa kết nối được dịch vụ AI. Hãy kiểm tra backend/cấu hình và thử lại; câu hỏi chưa được tự gửi lại.',evidence=[],verified=False)
    except Exception:
        result = dict(answer='Lượt chat chưa hoàn tất. Bạn có thể thử lại; không có tác vụ thu thập nào được tạo.',evidence=[],verified=False)
    else:
        if st.session_state['ai_chat_open']:
            st.session_state['ai_chat_stream_id'] = len(st.session_state['ai_chat_messages'])
    messages=st.session_state['ai_chat_messages']
    st.session_state['ai_chat_messages']=messages+[dict(role='assistant',content=result['answer'],result=result)]
    _read_agent_quota.clear()
    if not st.session_state.get('ai_chat_open'):
        st.session_state['ai_chat_unread'] = True


def _reply_chunks(content):
    # Keep whitespace, table rows, and the header plus separator intact.
    parts = REPLY_PARTS.findall(content)
    chunk_size = 2
    if len(content) > 600:
        chunk_size = max(2, ceil(len(parts) / STREAM_MAX_CHUNKS))
    for offset in range(0, len(parts), chunk_size):
        if offset:
            sleep(STREAM_PAUSE)
        yield ''.join(parts[offset:offset + chunk_size])


def _message_body(message, *, stream=False):
    content = message['content']
    result = message.get('result') or {}
    if message['role'] == 'assistant' and (
        stream or result.get('answer_kind') or re.search(r'[`*_]|\[|^\s*(?:[-+>#|]|\d+\.)\s', content, re.MULTILINE)
    ):
        # Keep remote Markdown image embeds out of the transcript and stream.
        content = content.replace('![', '[')
        if stream and len(content.strip()) >= 48 and st.context.headers.get('Sec-WebSocket-Key'):
            st.write_stream(_reply_chunks(content))
        else:
            st.markdown(content)
    else:
        st.text(content)


def _date_label(value):
    try:
        return datetime.fromisoformat(value).strftime('%d/%m/%Y %H:%M')
    except (ValueError,TypeError):
        return str(value or '')


def _evidence(api,result, index):
    evidence = result.get('evidence',[])
    allow_ui_actions = result.get('allow_ui_actions', True)
    # Search choices remain actionable even if a following clarification is needed.
    for n, step in enumerate(evidence):
        payload = step['result']
        if step['tool'] == 'search_collections':
            for row in payload.get('data') or []:
                with st.container(border=True, gap='xxsmall',
                                  key=f'ai_evidence_card_{index}_{n}_{row["collection_id"]}'):
                    st.text(row['name'])
                    st.caption(f"{_date_label(row['requested_start'])} → {_date_label(row['requested_end'])}")
                    if not allow_ui_actions:
                        continue
                    with st.container(horizontal=True, gap='xxsmall'):
                        st.button('Chọn và tiếp tục',key=f'ai_pick_{index}_{n}_{row["collection_id"]}',
                                  on_click=_choose_and_continue,args=(api,row['collection_id'],row['name'],index),
                                  disabled=bool(st.session_state.get('ai_chat_pending')),help='Chọn bộ và gửi tiếp yêu cầu cho ERA')
                        for target,label in [('open_data','Xem dữ liệu'),('open_chart','Biểu đồ')]:
                            action=UIAction(type=target,collection_id=row['collection_id']).model_dump(mode='json')
                            st.button(label,key=f'ai_search_{target}_{index}_{n}_{row["collection_id"]}',
                                      on_click=execute_action,args=(api,action,index),disabled=bool(st.session_state.get('ai_chat_pending')))
            if payload.get('has_more'):
                st.caption('Còn kết quả khác. Bạn có thể yêu cầu xem tiếp hoặc tìm cụ thể hơn.')
    if not evidence:
        return
    last = evidence[-1]['result']
    p = last.get('provenance') or {}
    if p:
        tz_text = p.get('timezone') or 'UTC+7'
        if p.get('start'):
            st.caption(f"{_date_label(p['start'])} → {_date_label(p['end'])} · {tz_text}")
        else:
            st.caption(f"{tz_text}")
    data = last.get('data')
    if allow_ui_actions and evidence[-1]['tool']=='prepare_collection' and last['status']=='ok':
        from frontend.era_collection import render_collection_draft
        render_collection_draft(api,data,index)
        return
    if allow_ui_actions and evidence[-1]['tool']=='prepare_view' and last['status']=='needs_clarification' and isinstance(data,dict) and data.get('choices'):
        _view_form(api,data,index)
    if evidence[-1]['tool']=='answer_question' and isinstance(data,dict):
        references=[]
        for source in data.get('sources',[]):
            for reference in source.get('references',[]):
                label=f"{reference['path']}:{reference['line']}" if reference.get('line') else str(reference['path'])
                if label not in references:
                    references.append(label)
        if references:
            with st.expander('Nguồn trong dự án'):
                for reference in references:
                    st.text(reference)
    if evidence[-1]['tool']=='describe_collection' and isinstance(data,dict):
        st.text(data['name'])
        st.caption(f"{_date_label(data['requested_start'])} → {_date_label(data['requested_end'])}")
        st.caption('Biến: '+', '.join(variable_label(v) for v in data['variables']))
    if evidence[-1]['tool']=='read_collection_quality' and isinstance(data,dict):
        for issue in data.get('issues',[]):
            st.text(f"{variable_label(issue['variable']) if issue.get('variable') else 'Toàn bộ'}: {issue['message']}")
        if last.get('has_more'):
            st.caption('Còn cảnh báo khác. Bạn có thể yêu cầu xem tiếp.')
    if isinstance(data,dict) and data.get('periods'):
        st.dataframe(data['periods'],hide_index=True,width='stretch')
        if data.get('has_more'):
            st.caption('Còn kỳ tổng hợp khác. Bạn có thể yêu cầu xem tiếp.')
    metadata = last.get('metadata') or {}
    details = p or (data if evidence[-1]['tool']=='describe_collection' and isinstance(data,dict) else {})
    # Only user-facing facts. Tool names/arguments and raw JSON stay out of chat.
    if details.get('dataset') or metadata:
        with st.expander('Chi tiết dữ liệu'):
            if details.get('dataset'):
                st.text('Bộ nguồn: '+details['dataset'])
            grid=details.get('grid_location')
            if grid:
                st.text(f"Điểm lưới: {grid['latitude']:g}, {grid['longitude']:g}")
            if metadata.get('unit'):
                st.text('Đơn vị: '+metadata['unit'])
            if metadata.get('coverage') is not None:
                st.text(f"Độ phủ: {metadata['coverage']:.1%}")
            if metadata.get('expected_count') is not None:
                st.text(f"Giờ nguồn đã có: {metadata.get('available_count','—')} / {metadata['expected_count']}")
            quality=metadata.get('collection_quality') or {}
            if quality.get('issue_count') is not None:
                st.text(f"Cảnh báo chất lượng: {quality['issue_count']}")
            for gap in metadata.get('missing_ranges',[]):
                st.text(f"Thiếu {variable_label(gap.get('variable',''))}: {_date_label(gap.get('start'))} → {_date_label(gap.get('end'))} ({gap.get('count','—')} giờ)")
            if metadata.get('missing_ranges_truncated'):
                st.caption('Chưa hiển thị hết các khoảng thiếu. Bạn có thể thu hẹp khoảng ngày để kiểm tra.')
    cid = p.get('collection_id') or (data.get('collection_id') if isinstance(data,dict) else None)
    if allow_ui_actions and cid and not result.get('actions'):
        st.button('Mở trong Biểu đồ',key=f'ai_chart_{index}',icon=':material/monitoring:',
                  on_click=_chart,args=(api,cid,index),type='tertiary')
    if allow_ui_actions:
        _actions(api,result,index)


def _actions(api,result,index):
    valid_actions=[]
    for raw in result.get('actions',[]):
        try:
            valid_actions.append(UIAction.model_validate(raw))
        except ValueError:
            continue
    if valid_actions:
        first=valid_actions[0]
        if first.parameters and result.get('evidence') and result['evidence'][-1].get('tool')=='prepare_view':
            p=first.parameters
            st.caption(f"{variable_label(p.variable)} · {VIEW_LABELS[first.view_kind]} · "+
                       {'hourly':'Giờ','daily':'Ngày','monthly':'Tháng','yearly':'Năm'}[p.frequency])
        is_compare = bool(result.get('evidence') and result['evidence'][-1].get('tool') == 'analyze_comparison')
        with st.container(horizontal=True, gap='xxsmall', key=f'ai_action_row_{index}'):
            for n, action in enumerate(valid_actions):
                if is_compare and len(valid_actions) == 2:
                    label = 'Mở Bộ A' if n == 0 else 'Mở Bộ B'
                else:
                    label={'find_data':'Mở kết quả trong Kho dữ liệu','open_data':'Xem dữ liệu','open_chart':'Mở trong Biểu đồ'}[action.type]
                evidence=(result.get('evidence') or [{}])[-1]
                pattern=((evidence.get('result') or {}).get('data') or {}).get('daily_pattern') if evidence.get('tool')=='analyze_chart' else None
                segment=bool(n==0 and pattern and abs(pattern['notable_delta'])>1e-9 and action.type=='open_chart')
                if segment:
                    label='Xem đoạn biểu đồ · '+pattern['notable_day']
                st.button(label,key=f'ai_action_{index}_{n}',on_click=execute_action,args=(api,action.model_dump(mode='json'),index,segment),
                          disabled=bool(st.session_state.get('ai_chat_pending')),type='primary' if n==0 else 'secondary')
    error=st.session_state.get('ai_chat_action_error')
    if error and error[0]==index:
        notify_error(f"Lỗi AI: {error[1]}")


def _view_form(api,data,index):
    draft,choices=data['draft'],data['choices']
    local=timezone(timedelta(hours=7))
    lo,hi=(datetime.fromisoformat(choices[k]).astimezone(local) for k in ['requested_start','requested_end'])
    start=datetime.fromisoformat(draft['start']).astimezone(local) if draft.get('start') else None
    end=datetime.fromisoformat(draft['end']).astimezone(local) if draft.get('end') else None
    from backend.app.domain.public_variables import public_variables
    variables=public_variables(choices['variables'])
    if not variables:
        st.info('Bộ dữ liệu chưa có biến chính được hỗ trợ.')
        return
    selected=next((i for i,v in enumerate(variables) if variable_label(v)==variable_label(draft.get('variable') or '')),None)
    grids=choices['grids']
    grid=dict(latitude=draft.get('latitude'),longitude=draft.get('longitude'))
    with st.form(f'ai_view_form_{index}'):
        variable=st.selectbox('Biến',variables,index=selected,format_func=variable_label,key=f'ai_view_variable_{index}')
        grid_index=st.selectbox('Điểm lưới',range(len(grids)),index=grids.index(grid) if grid in grids else None,
            format_func=lambda i:f"{grids[i]['latitude']}, {grids[i]['longitude']}",key=f'ai_view_grid_{index}')
        left,right=st.columns(2)
        a=left.date_input('Từ ngày',value=start.date() if start and lo.date()<=start.date()<=hi.date() else None,
                          min_value=lo.date(),max_value=hi.date(),key=f'ai_view_start_{index}', format="DD/MM/YYYY")
        b=right.date_input('Đến ngày',value=end.date() if end and lo.date()<=end.date()<=hi.date() else None,
                          min_value=lo.date(),max_value=hi.date(),key=f'ai_view_end_{index}', format="DD/MM/YYYY")
        hour_a=left.time_input('Từ giờ',value=start.time() if start else datetime.min.time(),step=3600,key=f'ai_view_start_hour_{index}')
        hour_b=right.time_input('Đến giờ',value=end.time() if end else datetime.min.replace(hour=23).time(),step=3600,key=f'ai_view_end_hour_{index}')
        frequencies=(['monthly'] if draft['view_kind']=='heatmap' else ['hourly'] if draft['target']=='open_data' or draft['view_kind'] in {'map','statistics'} else ['hourly','daily','monthly','yearly'])
        frequency=st.selectbox('Chu kỳ',frequencies,index=frequencies.index(draft['frequency']) if draft.get('frequency') else None,
            format_func=lambda f:dict(hourly='Giờ',daily='Ngày',monthly='Tháng',yearly='Năm')[f],key=f'ai_view_frequency_{index}')
        if st.form_submit_button('Mở kết quả',key=f'ai_view_submit_{index}',type='primary'):
            if variable is None or grid_index is None or a is None or b is None or hour_a is None or hour_b is None or frequency is None:
                st.warning('Chọn đủ biến, điểm lưới, ngày giờ và chu kỳ.')
            else:
                action=dict(type=draft['target'],collection_id=data['collection_id'],view_kind=draft['view_kind'],
                    parameters=dict(variable=variable,**grids[grid_index],frequency=frequency,aggregation='auto',
                        start=datetime.combine(a,hour_a,local).isoformat(),end=datetime.combine(b,hour_b,local).isoformat()))
                execute_action(api,action,index)


def _render_context_actions(api, context, comparison, selected_name, *, disabled):
    view_name = 'Bộ đang mở'
    if context:
        saved = st.session_state.get(context['page'] + '_result')
        if saved and saved[0] == context['collection_id']:
            view_name = saved[2].get('place_name') or view_name

    if selected_name:
        label = f'Đang hỏi · {selected_name}'
    elif comparison:
        variable = variable_label(comparison['variable'])
        label = f"Đang so sánh · {comparison['place_a']} / {comparison['place_b']} · {variable}"
    else:
        label = f'Đang xem · {view_name}'
        params = context['parameters']
        if params:
            variable = ('Khí hậu tháng · Nhiệt độ và lượng mưa' if context['view_kind'] == 'monthly_climate'
                        else variable_label(params['variable']))
            label += f" · {variable} · {_date_label(params['start'])} → {_date_label(params['end'])}"

    with st.container(horizontal=True, vertical_alignment='center', wrap=False,
                      gap='xxsmall', key='ai_chat_context'):
        escaped = escape(label)
        st.html(f'<div class="chat-context-label" title="{escaped}">{escaped}</div>')
        if selected_name:
            st.button('Bỏ chọn', key='ai_chat_unselect', icon=':material/close:', type='tertiary',
                      disabled=disabled, on_click=_unselect, help='Bỏ chọn bộ dữ liệu')

    if comparison:
        prompts = contextual_quick_prompts(context, comparison=comparison)
        prompts.append(('So sánh mức trung bình', 'Đối chiếu giá trị trung bình của hai bộ A và B đang xem.'))
        keys = [f'era_compare_prompt_{i}' for i in range(len(prompts))]
    elif context and context['parameters']:
        prompts = contextual_quick_prompts(context)
        keys = ['era_analyze_current', 'era_quick_prompt_1', 'era_quick_prompt_2']
    else:
        prompts = contextual_quick_prompts(context, selected_name=selected_name) if selected_name else [
            ('Tóm tắt bộ đang xem', 'Tóm tắt tổng quan và độ phủ của bộ dữ liệu đang xem.'),
            ('Kiểm tra cảnh báo', 'Kiểm tra các cảnh báo chất lượng của bộ dữ liệu đang xem.'),
        ]
        target = 'đã chọn' if selected_name else 'đang xem'
        prompts.append(('Tìm cực trị', f'Tìm cao nhất và thấp nhất trong bộ dữ liệu {target}.'))
        keys = [f'era_selected_prompt_{i}' for i in range(len(prompts))]

    with st.container(horizontal=True, gap='xxsmall', key='era_quick_prompts'):
        for i, (key, (label, prompt)) in enumerate(zip(keys, prompts, strict=True)):
            st.button(label, key=key, disabled=disabled, on_click=_submit, args=(api, prompt),
                      type='primary' if i == 0 else 'secondary')


def _render_composer(api, messages, *, disabled):
    with st.container(horizontal=True, vertical_alignment='center', wrap=False,
                      gap='xxsmall', key='ai_chat_composer'):
        st.chat_input('Hỏi về dữ liệu hoặc biểu đồ…', key='ai_chat_input', max_chars=2000, disabled=disabled,
                      submit_mode='disable', on_submit=_submit_input, args=(api,))
        if messages:
            st.download_button(
                'Xuất .md', data=format_chat_export(messages), file_name='era_chat_export.md',
                mime='text/markdown', key='ai_chat_export', icon=':material/download:',
                type='tertiary', help='Tải nội dung hội thoại dạng Markdown để đưa vào báo cáo',
                on_click='ignore',
            )


@st.fragment(key='era_chat')
@st.fragment
def render_ai_chat(api):
    st.session_state.setdefault('ai_chat_open',False)
    st.session_state.setdefault('ai_chat_messages',[])
    _collect()
    # Consume this before any widget, history callback, or stream can trigger a rerun.
    stream_id = st.session_state.pop('ai_chat_stream_id', None)
    sync_history(api)
    pending = st.session_state.get('ai_chat_pending')
    messages = st.session_state['ai_chat_messages']
    st.html(_launcher_assets(CSS_PATH.stat().st_mtime_ns, LINES_PATH.stat().st_mtime_ns),
            unsafe_allow_javascript=True)
    with st.container(key='ai_chat_launcher'):
        st.html('<div class="pet-launch-art">'+themed_pet_art(unread=st.session_state.get('ai_chat_unread',False))+
                '<span class="pet-launch-caption">ERA</span></div>'
                '<div class="pet-launch-lines" aria-hidden="true"><span></span></div>')
        st.button('AI chat',key='ai_chat_toggle',type='tertiary',
                  on_click=_toggle)
    if not st.session_state['ai_chat_open']:
        return
    history_loaded = st.session_state.get('ai_chat_history_loaded')
    disabled = bool(pending) or not history_loaded
    comparison = applied_comparison(st.session_state)
    context = applied_view(st.session_state, st.query_params)
    selected_name = None
    if st.session_state.get('ai_chat_selected'):
        selected_name = st.session_state.get('ai_chat_selected_name') or 'Bộ đã chọn'
    has_context = bool(selected_name or comparison or context)

    with st.container(key='ai_chat_shell', gap='xsmall'):
        expanded = st.session_state.get('ai_chat_expanded', False)
        expanded_attr = ' data-expanded="true"' if expanded else ''
        with st.container(horizontal=True, vertical_alignment='center', wrap=False,
                          gap='xxsmall', key='ai_chat_header'):
            subtitle_text, quota = _quota_info(api)
            if quota:
                pct = round(quota['ratio'] * 100)
                art_html = (
                    '<details class="pet-quota-menu">'
                    '<summary class="pet-heading-art" title="Nhấn để xem lưu lượng & thời gian phục hồi">'
                    + themed_pet_art(small=True) +
                    '</summary>'
                    '<div class="pet-quota-card">'
                    f'<div class="pet-quota-title">{escape(quota["headline"])}</div>'
                    f'<div class="pet-quota-bar"><span style="width:{pct}%"></span></div>'
                    f'<div class="pet-quota-detail">{escape(quota["detail"])}</div>'
                    '</div></details>'
                )
            else:
                art_html = '<div class="pet-heading-art">' + themed_pet_art(small=True) + '</div>'
            st.html(f'<div class="pet-heading"{expanded_attr}>{art_html}'
                    f'<div><strong>ERA</strong><small class="pet-subtitle"><span class="pet-online-dot"></span>{escape(subtitle_text)}</small></div></div>')
            st.button(
                'Thu gọn' if expanded else 'Mở rộng',
                key='ai_chat_expand',
                on_click=_toggle_expand,
                icon=':material/close_fullscreen:' if expanded else ':material/open_in_full:',
                type='tertiary',
                help='Thu gọn' if expanded else 'Mở rộng',
            )
            st.button('Cuộc trò chuyện mới', key='ai_chat_clear', on_click=_clear, disabled=disabled,
                      icon=':material/edit_square:', type='tertiary', help='Cuộc trò chuyện mới')
            st.button('Đóng chat', key='ai_chat_close', on_click=_close,
                      icon=':material/close:', type='tertiary', help='Đóng')

        transcript = st.container(height=520 if expanded else 320, key='ai_chat_messages',
                                  gap='xsmall', autoscroll=True, border=False)
        with st.container(key='ai_chat_footer', gap='xsmall'):
            if messages and has_context:
                _render_context_actions(api, context, comparison, selected_name, disabled=disabled)
            _render_composer(api, messages, disabled=disabled)
            if not history_loaded:
                st.caption('Đang khôi phục lịch sử…')
            if st.session_state.get('ai_chat_history_error'):
                st.warning(st.session_state['ai_chat_history_error'])

        with transcript:
            if not messages:
                with st.container(key='ai_chat_welcome', gap='xsmall'):
                    st.html('<div class="pet-welcome"><div class="pet-welcome-art">'+themed_pet_art(small=True)+
                            '</div><h2>ERA — Trợ lý khí tượng</h2><p>Khám phá dữ liệu, kiểm tra độ phủ và phân tích biểu đồ đang xem.</p></div>')
                    if has_context:
                        _render_context_actions(api, context, comparison, selected_name, disabled=disabled)
                    else:
                        labels = ['Tìm dữ liệu đã lưu', 'Hướng dẫn vẽ biểu đồ', 'ERA có thể giúp gì?']
                        icons = ['folder_open', 'monitoring', 'help_outline']
                        with st.container(key='ai_chat_suggestions', gap='xsmall'):
                            for n, suggestion in enumerate(SUGGESTIONS):
                                st.button(labels[n], key=f'ai_suggestion_{n}', disabled=disabled,
                                          icon=f':material/{icons[n]}:', on_click=_submit,
                                          args=(api, suggestion), width='stretch', type='secondary')
            start=max(0,len(messages)-st.session_state.get('ai_chat_visible_limit',40))
            if start:
                st.button('Xem tin trước',key='ai_chat_older',on_click=_show_older,width='stretch',type='tertiary')
            for i in range(start,len(messages)):
                message=messages[i]
                role = message['role']
                avatar = ':material/cloud:' if role == 'assistant' else ':material/person:'
                with st.container(key=f'ai_chat_{role}_{i}', gap=None), st.chat_message(role, avatar=avatar):
                    _message_body(message, stream=(i == stream_id and not message.get('restored')))
                    if message.get('result'):
                        with st.container(key=f'ai_reply_details_{i}', gap='xxsmall'):
                            try:
                                _evidence(api, message['result'], i)
                            except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                                if not message.get('restored'):
                                    raise
                                st.caption('Chi tiết cũ không đọc được; nội dung trả lời vẫn được giữ.')
            if pending:
                with st.container(key='ai_chat_thinking', gap=None), st.chat_message('assistant', avatar=':material/cloud:'):
                    st.html('<div class="chat-wait" role="status">Đang xử lý yêu cầu…'
                            '<span class="chat-wait-dots" aria-hidden="true"><i></i><i></i><i></i></span></div>')
