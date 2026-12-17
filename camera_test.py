import streamlit as st
from streamlit_webrtc import webrtc_streamer, WebRtcMode

st.set_page_config(page_title="WebRTC Camera Test")

st.title("ATHLETIX AI - Camera Test")

st.write("START click kar ani camera permission Allow kar.")

ctx = webrtc_streamer(
    key="camera-test",
    mode=WebRtcMode.SENDRECV,
    media_stream_constraints={
        "video": True,
        "audio": False,
    },
    async_processing=True,
)

if ctx.state.playing:
    st.success("WebRTC connection started!")
else:
    st.info("START click karun connection check kar.")