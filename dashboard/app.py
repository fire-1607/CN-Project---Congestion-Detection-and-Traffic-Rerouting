import json
import time
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st


# --------------------------------------------------
# FILE PATHS
# --------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]

CONTROLLER_FILE = ROOT / 'results' / 'live_controller.json'

UDP_FILES = [
    ROOT / 'results' / 'live_udp_h3.json',
    ROOT / 'results' / 'live_udp_h4.json'
]


# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title='SDN | Congestion & Rerouting',
    page_icon='🌐',
    layout='wide'
)


# --------------------------------------------------
# BLACK THEME CSS
# --------------------------------------------------

st.markdown("""
<style>

:root {
    color-scheme: dark;
}

.stApp {
    background: #050505;
    color: #ffffff;
}

[data-testid="stHeader"] {
    background: #050505;
}

[data-testid="stSidebar"] {
    background: #0a0a0a;
}

.block-container {
    max-width: 1600px;
    padding-top: 1.5rem;
    padding-bottom: 2rem;
}

h1 {
    color: #ffffff !important;
    font-size: 2.2rem !important;
    font-weight: 800 !important;
    letter-spacing: -0.03em;
}

h2, h3 {
    color: #f1f1f1 !important;
}

p, label, span {
    color: inherit;
}

[data-testid="stMetric"] {
    background: linear-gradient(145deg, #151515, #0c0c0c);
    border: 1px solid #292929;
    border-radius: 14px;
    padding: 18px;
    box-shadow: 0 5px 20px #00000080;
}

[data-testid="stMetricLabel"] {
    color: #a9a9a9 !important;
    font-size: 0.9rem !important;
}

[data-testid="stMetricValue"] {
    color: #ffffff !important;
    font-size: 1.8rem !important;
    font-weight: 800 !important;
}

.panel {
    background: #101010;
    border: 1px solid #292929;
    border-radius: 15px;
    padding: 16px 18px;
    margin-bottom: 14px;
    box-shadow: 0 5px 20px #00000070;
}

.subtle {
    color: #999999;
    font-size: 0.86rem;
}

.pill {
    display: inline-block;
    padding: 6px 11px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 0.78rem;
    margin-right: 6px;
}

.good {
    background: #073b2c;
    color: #5dffc0;
    border: 1px solid #087b56;
}

.warn {
    background: #49330b;
    color: #ffd36b;
    border: 1px solid #98701e;
}

.bad {
    background: #491522;
    color: #ff899b;
    border: 1px solid #a32e48;
}

div[data-testid="stDataFrame"] {
    border: 1px solid #292929;
    border-radius: 10px;
    overflow: hidden;
}

[data-testid="stInfo"] {
    background: #151515;
    border: 1px solid #333333;
    color: #dddddd;
}

hr {
    border-color: #292929;
}

</style>
""", unsafe_allow_html=True)


# --------------------------------------------------
# READ JSON FILES
# --------------------------------------------------

def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


# --------------------------------------------------
# AGGREGATE UDP RECEIVER DATA
# --------------------------------------------------

def aggregate_udp():

    records = [read_json(path) for path in UDP_FILES]

    records = [r for r in records if r]

    if not records:
        return {}

    latest = max(
        records,
        key=lambda r: r.get('timestamp', 0)
    )

    total_received = sum(
        r.get('packets_received', 0) for r in records
    )

    total_sent = sum(
        r.get('packets_sent', 0) for r in records
    )

    total_lost = max(0, total_sent - total_received)

    weighted_delay = sum(
        r.get('mean_one_way_delay_ms', 0)
        * r.get('packets_received', 0)
        for r in records
    )

    delay = (
        weighted_delay / total_received
        if total_received else 0.0
    )

    throughput = sum(
        r.get('throughput_mbps', 0)
        for r in records
    )

    loss = (
        100 * total_lost / total_sent
        if total_sent else 0.0
    )

    history_by_time = {}

    for record in records:

        for point in record.get('history', []):

            key = (
                round(point.get('timestamp', 0))
                if point.get('timestamp')
                else point.get('time')
            )

            row = history_by_time.setdefault(
                key,
                {
                    'time': point.get('time', ''),
                    'timestamp': point.get('timestamp', 0),
                    'throughput_mbps': 0.0,
                    'delay_weighted': 0.0,
                    'received_weight': 0,
                    'packet_loss_percent': 0.0,
                    'loss_weight': 0
                }
            )

            row['throughput_mbps'] += point.get(
                'throughput_mbps', 0
            )

            weight = max(
                1,
                point.get('packets_received', 0)
            )

            row['delay_weighted'] += (
                point.get('mean_one_way_delay_ms', 0)
                * weight
            )

            row['received_weight'] += weight

            row['packet_loss_percent'] += (
                point.get('packet_loss_percent', 0)
                * weight
            )

            row['loss_weight'] += weight

    history = []

    for row in sorted(
        history_by_time.values(),
        key=lambda x: x['timestamp']
    )[-180:]:

        history.append({
            'time': row['time'],
            'timestamp': row['timestamp'],
            'throughput_mbps': row['throughput_mbps'],
            'mean_one_way_delay_ms':
                row['delay_weighted'] /
                max(1, row['received_weight']),
            'packet_loss_percent':
                row['packet_loss_percent'] /
                max(1, row['loss_weight'])
        })

    return {
        'timestamp': latest.get('timestamp', 0),
        'packets_received': total_received,
        'packets_sent': total_sent,
        'packets_lost': total_lost,
        'packet_loss_percent': loss,
        'throughput_mbps': throughput,
        'mean_one_way_delay_ms': delay,
        'history': history,

        'receiver_online': all(
            time.time() - r.get('timestamp', 0) < 8
            for r in records
        ),

        'traffic_active': any(
            r.get('traffic_active')
            for r in records
        ),

        'senders_finished': sum(
            r.get('senders_finished', 0)
            for r in records
        ),

        'expected_senders': sum(
            r.get('expected_senders', 0)
            for r in records
        )
    }


# --------------------------------------------------
# REUSABLE LINE CHART
# --------------------------------------------------

def line_chart(
    frame,
    field,
    title,
    unit,
    color,
    threshold=None
):

    fig = go.Figure()

    if not frame.empty and field in frame:

        fig.add_trace(
            go.Scatter(
                x=frame['time'],
                y=frame[field],
                mode='lines',
                line=dict(
                    color=color,
                    width=3
                ),
                fill='tozeroy',
                fillcolor='rgba(255,255,255,0.04)',
                name=title
            )
        )

    if threshold is not None:

        fig.add_hline(
            y=threshold,
            line_dash='dash',
            line_color='#ffbd59',
            annotation_text=f'{threshold:g} {unit}'
        )

    fig.update_layout(
        height=275,
        margin=dict(l=12, r=12, t=12, b=12),

        paper_bgcolor='#101010',
        plot_bgcolor='#101010',

        font=dict(
            color='#dddddd',
            size=11
        ),

        showlegend=False,

        xaxis=dict(
            title='Time',
            gridcolor='#292929',
            linecolor='#444444'
        ),

        yaxis=dict(
            title=unit,
            gridcolor='#292929',
            zerolinecolor='#444444'
        )
    )

    return fig


# --------------------------------------------------
# LOAD DATA
# --------------------------------------------------

controller = read_json(CONTROLLER_FILE)

udp = aggregate_udp()

route = controller.get(
    'active_route',
    'unknown'
)

switches = controller.get(
    'connected_switches',
    []
)

controller_online = (
    bool(controller)
    and time.time() - controller.get('timestamp', 0) < 8
)

receiver_online = udp.get(
    'receiver_online',
    False
)

route_label = (
    'PATH B · BACKUP via S3'
    if route == 'backup'
    else 'PATH A · PRIMARY via S2'
)


# --------------------------------------------------
# DASHBOARD HEADER
# --------------------------------------------------

st.title(
    'SDN Congestion Detection & Traffic Rerouting'
)

st.markdown(
    '<div class="subtle">'
    'MULTI-HOST UDP TESTBED  ·  OPENFLOW 1.3  ·  '
    'LIVE PERFORMANCE MONITORING'
    '</div>',
    unsafe_allow_html=True
)


# --------------------------------------------------
# CONNECTION STATUS
# --------------------------------------------------

status1, status2, status3 = st.columns([1, 1, 2])

with status1:

    st.markdown(
        f'<span class="pill '
        f'{"good" if controller_online else "bad"}">'
        f'{"● CONTROLLER ONLINE" if controller_online else "● CONTROLLER OFFLINE"}'
        f'</span>',
        unsafe_allow_html=True
    )

with status2:

    st.markdown(
        f'<span class="pill '
        f'{"good" if receiver_online else "warn"}">'
        f'{"● RECEIVERS ONLINE" if receiver_online else "● WAITING FOR RECEIVERS"}'
        f'</span>',
        unsafe_allow_html=True
    )

with status3:

    st.markdown(
        f'<span class="pill '
        f'{"good" if route == "backup" else "warn"}">'
        f'{route_label}'
        f'</span> '
        f'<span class="subtle">'
        f'Switches connected: {len(switches)}/4'
        f'</span>',
        unsafe_allow_html=True
    )


# --------------------------------------------------
# NETWORK TOPOLOGY
# --------------------------------------------------

st.markdown(
    '<div class="panel">',
    unsafe_allow_html=True
)

st.subheader(
    'Live Network Topology & SDN Control Plane'
)

positions = {
    'h1': (0.05, 0.72),
    'h2': (0.05, 0.28),
    's1': (0.27, 0.5),
    's2': (0.49, 0.78),
    's3': (0.49, 0.22),
    's4': (0.72, 0.5),
    'h3': (0.94, 0.72),
    'h4': (0.94, 0.28),
    'ctrl': (0.49, 0.5)
}

fig = go.Figure()

links = [
    ('h1', 's1', 'host'),
    ('h2', 's1', 'host'),
    ('s1', 's2', 'primary'),
    ('s2', 's4', 'primary'),
    ('s1', 's3', 'backup'),
    ('s3', 's4', 'backup'),
    ('s4', 'h3', 'host'),
    ('s4', 'h4', 'host')
]

active_kind = (
    'backup'
    if route == 'backup'
    else 'primary'
)

for a, b, kind in links:

    x1, y1 = positions[a]
    x2, y2 = positions[b]

    active = (
        kind == 'host'
        or kind == active_kind
    )

    color = (
        '#19e0a4'
        if active
        else (
            '#ff647c'
            if kind == 'primary'
            and controller.get('congestion')
            else '#555555'
        )
    )

    fig.add_trace(
        go.Scatter(
            x=[x1, x2],
            y=[y1, y2],
            mode='lines',

            line=dict(
                color=color,
                width=6 if active and kind != 'host' else 3,
                dash='solid' if active else 'dot'
            ),

            hoverinfo='text',

            text=[
                f'{a.upper()} ↔ {b.upper()} · '
                f'{"ACTIVE" if active else "STANDBY"}'
            ] * 2,

            showlegend=False
        )
    )


# Network nodes

node_names = [
    'h1', 'h2', 's1', 's2',
    's3', 's4', 'h3', 'h4'
]

for name in node_names:

    x, y = positions[name]

    host = name.startswith('h')

    connected = (
        not name.startswith('s')
        or int(name[1]) in switches
    )

    color = (
        '#61b8f5'
        if host
        else (
            '#aa8cf4'
            if connected
            else '#555555'
        )
    )

    label = (
        name.upper()
        + (
            '<br>' + {
                'h1': '10.0.0.1',
                'h2': '10.0.0.2',
                'h3': '10.0.0.3',
                'h4': '10.0.0.4'
            }.get(name, '')
            if host else ''
        )
    )

    fig.add_trace(
        go.Scatter(
            x=[x],
            y=[y],
            mode='markers+text',

            marker=dict(
                size=34 if host else 31,
                color=color,
                line=dict(
                    color='#ffffff',
                    width=1.5
                )
            ),

            text=[label],
            textposition='middle center',

            textfont=dict(
                color='#080808',
                size=10
            ),

            hoverinfo='text',
            hovertext=[name.upper()],
            showlegend=False
        )
    )


# Controller marker

fig.add_trace(
    go.Scatter(
        x=[0.49],
        y=[0.96],
        mode='markers+text',

        marker=dict(
            size=28,
            color='#f4b942',
            symbol='diamond',
            line=dict(
                color='#fff2cf',
                width=1.5
            )
        ),

        text=['SDN<br>CTRL'],
        textposition='middle center',

        textfont=dict(
            color='#201600',
            size=9
        ),

        hovertext=[
            controller.get(
                'controller_role',
                'SDN controller'
            )
        ],

        hoverinfo='text',
        showlegend=False
    )
)


# Controller control links

for sw in ('s1', 's2', 's3', 's4'):

    x2, y2 = positions[sw]

    fig.add_trace(
        go.Scatter(
            x=[0.49, x2],
            y=[0.92, y2 + 0.06],
            mode='lines',

            line=dict(
                color='#f4b942',
                width=1.2,
                dash='dash'
            ),

            hoverinfo='skip',
            showlegend=False
        )
    )


fig.update_layout(
    height=390,

    margin=dict(
        l=8,
        r=8,
        t=8,
        b=8
    ),

    paper_bgcolor='#101010',
    plot_bgcolor='#101010',

    xaxis=dict(
        visible=False,
        range=[0, 1]
    ),

    yaxis=dict(
        visible=False,
        range=[0, 1],
        scaleanchor='x'
    ),

    showlegend=False
)

st.plotly_chart(
    fig,
    use_container_width=True,
    config={'displayModeBar': False}
)


legend1, legend2, legend3 = st.columns(3)

legend1.markdown('🟢 **Active data path**')
legend2.markdown('⚪ **Standby data path**')
legend3.markdown('🟡 **Controller / OpenFlow control**')

st.markdown(
    f'<div class="subtle">'
    f'Controller role: '
    f'{controller.get("controller_role", "Waiting for controller telemetry…")}'
    f'</div>',
    unsafe_allow_html=True
)

st.markdown('</div>', unsafe_allow_html=True)


# --------------------------------------------------
# KEY PERFORMANCE INDICATORS
# --------------------------------------------------

st.subheader('Key Performance Indicators')

k1, k2, k3, k4 = st.columns(4)

with k1:

    st.metric(
        'Throughput',
        f'{udp.get("throughput_mbps", 0):.2f} Mbps',
        help='Aggregate measured UDP receive rate across h3 and h4.'
    )

with k2:

    st.metric(
        'Packet Loss',
        f'{udp.get("packet_loss_percent", 0):.2f} %',
        help='Aggregate sequence-number loss across both receivers.'
    )

with k3:

    st.metric(
        'Mean Latency',
        f'{udp.get("mean_one_way_delay_ms", 0):.2f} ms',
        help='Mean sender-to-receiver timestamp delay.'
    )

with k4:

    recovery = controller.get(
        'recovery_time_seconds'
    )

    st.metric(
        'Recovery Time',
        '—' if recovery is None else f'{recovery:.3f} s',
        help='Time from congestion detection until backup-path flow counters confirm traffic.'
    )


# --------------------------------------------------
# LIVE PERFORMANCE GRAPHS
# --------------------------------------------------

st.subheader('Live Performance Graphs')

history = udp.get('history', [])

frame = (
    pd.DataFrame(history)
    if history
    else pd.DataFrame()
)

chart_cols = st.columns(2)

chart_specs = [
    (
        'throughput_mbps',
        'Throughput',
        'Mbps',
        '#27d7ed',
        None
    ),

    (
        'packet_loss_percent',
        'Packet Loss',
        '%',
        '#ff647c',
        None
    ),

    (
        'mean_one_way_delay_ms',
        'End-to-End Latency',
        'ms',
        '#aa8cf4',
        None
    )
]


for idx, (
    field,
    title,
    unit,
    color,
    threshold
) in enumerate(chart_specs):

    with chart_cols[idx % 2]:

        st.markdown(
            '<div class="panel">',
            unsafe_allow_html=True
        )

        st.subheader(title)

        if not frame.empty and field in frame:

            st.plotly_chart(
                line_chart(
                    frame,
                    field,
                    title,
                    unit,
                    color,
                    threshold
                ),
                use_container_width=True,
                config={'displayModeBar': False}
            )

        else:

            st.info(
                'Waiting for real UDP measurements. '
                'Start both receivers and the four traffic flows '
                'from the Mininet CLI.'
            )

        st.markdown('</div>', unsafe_allow_html=True)


# --------------------------------------------------
# RECOVERY TIME GRAPH
# --------------------------------------------------

with chart_cols[1]:

    st.markdown(
        '<div class="panel">',
        unsafe_allow_html=True
    )

    st.subheader('Recovery Time')

    recovery_rows = controller.get(
        'recovery_history',
        []
    )

    if recovery_rows:

        rf = pd.DataFrame(recovery_rows)

        recovery_fig = go.Figure(
            go.Bar(
                x=rf['time'],
                y=rf['recovery_time_seconds'],
                marker_color='#f4b942'
            )
        )

        recovery_fig.update_layout(
            height=275,

            margin=dict(
                l=12,
                r=12,
                t=12,
                b=12
            ),

            paper_bgcolor='#101010',
            plot_bgcolor='#101010',

            font=dict(
                color='#dddddd'
            ),

            xaxis_title='Reroute event',
            yaxis_title='Seconds',

            xaxis=dict(
                gridcolor='#292929'
            ),

            yaxis=dict(
                gridcolor='#292929'
            )
        )

        st.plotly_chart(
            recovery_fig,
            use_container_width=True,
            config={'displayModeBar': False}
        )

    else:

        st.info(
            'Recovery time appears after congestion is detected '
            'and the controller confirms packets on the backup path.'
        )

    st.markdown('</div>', unsafe_allow_html=True)


# --------------------------------------------------
# PATH LINK UTILIZATION
# --------------------------------------------------

ctrl_history = controller.get(
    'history',
    []
)

if ctrl_history:

    st.markdown(
        '<div class="panel">',
        unsafe_allow_html=True
    )

    st.subheader(
        'Supplementary: Path Link Utilization'
    )

    cf = pd.DataFrame(ctrl_history)

    util_fig = go.Figure()

    util_fig.add_trace(
        go.Scatter(
            x=cf['time'],
            y=cf['primary_utilization'],
            mode='lines',
            name='Primary · 2 Mbps',

            line=dict(
                color='#ff647c',
                width=2.5
            )
        )
    )

    util_fig.add_trace(
        go.Scatter(
            x=cf['time'],
            y=cf['backup_utilization'],
            mode='lines',
            name='Backup · 10 Mbps',

            line=dict(
                color='#19e0a4',
                width=2.5
            )
        )
    )

    util_fig.add_hline(
        y=controller.get(
            'congestion_threshold_percent',
            70
        ),

        line_dash='dash',
        line_color='#f4b942',
        annotation_text='Congestion threshold'
    )

    util_fig.update_layout(
        height=280,

        margin=dict(
            l=12,
            r=12,
            t=12,
            b=12
        ),

        paper_bgcolor='#101010',
        plot_bgcolor='#101010',

        font=dict(
            color='#dddddd'
        ),

        yaxis_title='Utilization (%)',

        xaxis=dict(
            gridcolor='#292929'
        ),

        yaxis=dict(
            gridcolor='#292929'
        ),

        legend=dict(
            orientation='h',
            y=1.12
        )
    )

    st.plotly_chart(
        util_fig,
        use_container_width=True,
        config={'displayModeBar': False}
    )

    st.markdown('</div>', unsafe_allow_html=True)


# --------------------------------------------------
# CONTROLLER EVENT LOG
# --------------------------------------------------

st.markdown(
    '<div class="panel">',
    unsafe_allow_html=True
)

st.subheader(
    'Controller Event Log & Route Decisions'
)

events = controller.get(
    'events',
    []
)

if events:

    st.dataframe(
        pd.DataFrame(events),
        use_container_width=True,
        hide_index=True
    )

else:

    st.caption('No controller events yet.')


# Route transition history

route_events = controller.get(
    'route_history',
    []
)

if route_events:

    st.markdown(
        '**Route transition history**'
    )

    st.dataframe(
        pd.DataFrame(route_events),
        use_container_width=True,
        hide_index=True
    )

st.markdown('</div>', unsafe_allow_html=True)


# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.markdown(
    f'<div class="subtle">'
    f'Traffic receivers: {"online" if receiver_online else "waiting"}'
    f' · Completed sender streams: '
    f'{udp.get("senders_finished", 0)}/'
    f'{udp.get("expected_senders", 4)}'
    f' · Packets received: '
    f'{udp.get("packets_received", 0):,}'
    f' · Packets lost: '
    f'{udp.get("packets_lost", 0):,}'
    f' · Dashboard refresh: 1.5 s'
    f'</div>',
    unsafe_allow_html=True
)


# --------------------------------------------------
# AUTO REFRESH
# --------------------------------------------------

time.sleep(1.5)

st.rerun()
