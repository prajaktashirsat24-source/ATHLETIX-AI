import math
import threading
from datetime import datetime

import av
import cv2
import mediapipe as mp
import numpy as np
import streamlit as st
import streamlit.components.v1 as components

from streamlit_webrtc import VideoProcessorBase, webrtc_streamer


# ---------------- PAGE CONFIG ----------------
st.set_page_config(
    page_title="ATHLETIX AI",
    page_icon="🏆",
    layout="wide",
)


# ---------------- STYLING ----------------
st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(135deg, #101820, #172b3a);
        color: #ffffff;
    }
    [data-testid="stSidebar"] {
        background-color: #192633;
    }
    [data-testid="stSidebar"] * {
        color: #ffffff !important;
    }
    [data-testid="stMetric"] {
        background-color: #203747;
        padding: 16px;
        border-radius: 12px;
        border: 1px solid #35576a;
    }
    [data-testid="stMetricLabel"],
    [data-testid="stMetricLabel"] p,
    [data-testid="stMetricValue"],
    [data-testid="stMetricValue"] div {
        color: #ffffff !important;
        opacity: 1 !important;
    }
    .stApp h1, .stApp h2, .stApp h3,
    .stApp p, .stApp label, .stApp .stMarkdown {
        color: #ffffff;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------- SHARED DATA ----------------
if "athletix_stats" not in st.session_state:
    st.session_state.athletix_stats = {
        "squats": 0,
        "pushups": 0,
        "sessions": 0,
        "status": "Ready",
        "feedback": "Click START to begin",
        "knee_angle": None,
    }

if "athletix_stats_lock" not in st.session_state:
    st.session_state.athletix_stats_lock = threading.Lock()

stats = st.session_state.athletix_stats
stats_lock = st.session_state.athletix_stats_lock


# ---------------- MEDIAPIPE ----------------
mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils


# ---------------- ANGLE CALCULATION ----------------
def calculate_angle(a, b, c):
    """Calculate angle ABC in degrees."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    c = np.asarray(c, dtype=float)

    radians = (
        math.atan2(c[1] - b[1], c[0] - b[0])
        - math.atan2(a[1] - b[1], a[0] - b[0])
    )

    angle = abs(radians * 180.0 / math.pi)

    if angle > 180:
        angle = 360 - angle

    return angle


# ---------------- LIVE VOICE FEEDBACK ----------------
def speak_feedback(message, enabled):
    """Speak a changed feedback message after the user enables voice."""
    safe_message = (
        str(message)
        .replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace("\n", " ")
    )

    components.html(
        f"""
        <div style="font-family:Arial;color:white;background:#203747;
                    padding:8px;border-radius:8px;">
            <button id="voiceButton"
                style="background:#00b894;color:white;border:0;
                       padding:9px 14px;border-radius:7px;
                       cursor:pointer;font-weight:bold;">
                Enable English Voice
            </button>
            <span id="voiceStatus" style="margin-left:10px;">
                Voice is OFF
            </span>
        </div>

        <script>
            const message = '{safe_message}';
            const enabled = {str(bool(enabled)).lower()};
            const button = document.getElementById("voiceButton");
            const status = document.getElementById("voiceStatus");

            const enabledKey = "athletix_voice_enabled";
            const lastMessageKey = "athletix_last_voice_message";
            const lastTimeKey = "athletix_last_voice_time";

            function speakCurrentMessage() {{
                if (!("speechSynthesis" in window)) {{
                    status.textContent = "Voice not supported";
                    return;
                }}

                const lastMessage = localStorage.getItem(lastMessageKey);
                const lastTime = Number(
                    localStorage.getItem(lastTimeKey) || 0
                );
                const now = Date.now();

                if (message && message !== lastMessage &&
                    now - lastTime > 1800) {{
                    const speech = new SpeechSynthesisUtterance(message);
                    speech.lang = "en-US";
                    speech.rate = 1;
                    speech.pitch = 1;

                    window.speechSynthesis.cancel();
                    window.speechSynthesis.speak(speech);

                    localStorage.setItem(lastMessageKey, message);
                    localStorage.setItem(lastTimeKey, String(now));
                }}
            }}

            function updateVoiceButton() {{
                const voiceOn =
                    localStorage.getItem(enabledKey) === "true";

                button.textContent = voiceOn
                    ? "Disable English Voice"
                    : "Enable English Voice";

                status.textContent = voiceOn
                    ? "Voice is ON"
                    : "Voice is OFF";

                if (voiceOn && enabled) {{
                    speakCurrentMessage();
                }}
            }}

            button.addEventListener("click", function() {{
                const currentlyOn =
                    localStorage.getItem(enabledKey) === "true";

                localStorage.setItem(enabledKey, String(!currentlyOn));

                if (!currentlyOn && "speechSynthesis" in window) {{
                    const welcome = new SpeechSynthesisUtterance(
                        "English voice feedback enabled"
                    );
                    welcome.lang = "en-US";
                    window.speechSynthesis.cancel();
                    window.speechSynthesis.speak(welcome);
                }}

                updateVoiceButton();
            }});

            updateVoiceButton();
        </script>
        """,
        height=65,
    )


# ---------------- TWO-WAY VOICE ASSISTANT ----------------
def voice_assistant(squat_count, pushup_count, current_status):
    """
    Browser-side voice assistant.
    It can answer the displayed count/status snapshot and simple greetings.
    It does not control the WebRTC camera or start/stop exercise tracking.
    """
    components.html(
        f"""
        <div style="font-family:Arial;background:#203747;padding:12px;
                    border-radius:10px;color:white;">
            <button id="listenBtn"
                style="background:#00b894;color:white;padding:10px 14px;
                       border:0;border-radius:7px;cursor:pointer;
                       font-weight:bold;">
                🎙️ Start Listening
            </button>
            <p id="voiceResult" style="color:white;margin:10px 0 4px;">
                Press Start Listening and speak in English.
            </p>
            <small id="voiceSupport" style="color:#cbd5e1;">
                Chrome microphone permission may be required.
            </small>
        </div>

        <script>
        (() => {{
            const button = document.getElementById("listenBtn");
            const result = document.getElementById("voiceResult");
            const support = document.getElementById("voiceSupport");

            const Recognition =
                window.SpeechRecognition || window.webkitSpeechRecognition;

            const squats = {int(squat_count)};
            const pushups = {int(pushup_count)};
            const workoutStatus = {repr(str(current_status))};

            function speak(text) {{
                if (!("speechSynthesis" in window)) {{
                    support.textContent = "Speech output is not supported.";
                    return;
                }}
                window.speechSynthesis.cancel();
                const utterance = new SpeechSynthesisUtterance(text);
                utterance.lang = "en-US";
                utterance.rate = 1;
                window.speechSynthesis.speak(utterance);
            }}

            if (!Recognition) {{
                button.disabled = true;
                button.textContent = "Voice recognition unavailable";
                support.textContent =
                    "Use an updated Google Chrome browser.";
                return;
            }}

            const recognition = new Recognition();
            recognition.lang = "en-US";
            recognition.continuous = false;
            recognition.interimResults = false;

            let listening = false;

            button.addEventListener("click", () => {{
                if (listening) {{
                    recognition.stop();
                    return;
                }}
                try {{
                    recognition.start();
                    listening = true;
                    button.textContent = "Listening... (click to stop)";
                    result.textContent = "I am listening...";
                }} catch (error) {{
                    result.textContent =
                        "Could not start listening. Try again.";
                }}
            }});

            recognition.onresult = (event) => {{
                const spoken = event.results[0][0].transcript
                    .toLowerCase().trim();
                result.textContent = "You said: " + spoken;

                if (spoken.includes("how many") && spoken.includes("squat")) {{
                    speak("You have completed " + squats + " squats.");
                }} else if (
                    spoken.includes("how many") &&
                    (spoken.includes("push up") || spoken.includes("pushup"))
                ) {{
                    speak("You have completed " + pushups + " push-ups.");
                }} else if (
                    spoken.includes("status") ||
                    spoken.includes("workout status")
                ) {{
                    speak("Your current status is " + workoutStatus + ".");
                }} else if (
                    spoken.includes("hello") ||
                    spoken.includes("hi athletix") ||
                    spoken.includes("hey athletix")
                ) {{
                    speak("Hello! I am ATHLETIX AI. How can I help you?");
                }} else if (
                    spoken.includes("help") ||
                    spoken.includes("what can you do")
                ) {{
                    speak(
                        "You can ask how many squats, how many push-ups, "
                        + "or ask for your workout status."
                    );
                }} else {{
                    speak(
                        "Sorry, I did not understand. "
                        + "You can ask about your exercise count or status."
                    );
                }}
            }};

            recognition.onerror = (event) => {{
                result.textContent = "Voice error: " + event.error;
                if (event.error === "not-allowed") {{
                    support.textContent =
                        "Please allow microphone access for this page.";
                }}
            }};

            recognition.onend = () => {{
                listening = false;
                button.textContent = "🎙️ Start Listening";
            }};
        }})();
        </script>
        """,
        height=150,
    )


# ---------------- WEBRTC VIDEO PROCESSOR ----------------
class SquatProcessor(VideoProcessorBase):
    def __init__(self):
        self.pose = mp_pose.Pose(
            model_complexity=1,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.squat_stage = "UP"
        self.pushup_stage = "UP"

    def recv(self, frame):
        image = frame.to_ndarray(format="bgr24")
        image = cv2.flip(image, 1)

        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        results = self.pose.process(rgb_image)

        feedback = "Keep your full body visible"
        angle_value = None

        # The exercise choice is read from Streamlit session state here,
        # matching the user's current app structure.
        selected_exercise = st.session_state.get(
            "selected_exercise", "Squat"
        )

        if results.pose_landmarks:
            landmarks = results.pose_landmarks.landmark

            # ---------------- SQUAT ----------------
            if selected_exercise == "Squat":
                hip = landmarks[mp_pose.PoseLandmark.RIGHT_HIP.value]
                knee = landmarks[mp_pose.PoseLandmark.RIGHT_KNEE.value]
                ankle = landmarks[mp_pose.PoseLandmark.RIGHT_ANKLE.value]

                if min(
                    hip.visibility, knee.visibility, ankle.visibility
                ) > 0.5:
                    angle_value = calculate_angle(
                        [hip.x, hip.y],
                        [knee.x, knee.y],
                        [ankle.x, ankle.y],
                    )

                    if angle_value < 100:
                        if self.squat_stage == "UP":
                            self.squat_stage = "DOWN"
                        feedback = "Squat detected"

                    elif angle_value > 160:
                        if self.squat_stage == "DOWN":
                            with stats_lock:
                                stats["squats"] += 1
                            feedback = "Great! Squat completed"
                        else:
                            feedback = "Ready for squat"
                        self.squat_stage = "UP"
                    else:
                        feedback = "Keep going - move steadily"
                else:
                    feedback = "Keep hip, knee and ankle visible"

            # ---------------- PUSH-UP ----------------
            elif selected_exercise == "Push-up":
                shoulder = landmarks[
                    mp_pose.PoseLandmark.RIGHT_SHOULDER.value
                ]
                elbow = landmarks[
                    mp_pose.PoseLandmark.RIGHT_ELBOW.value
                ]
                wrist = landmarks[
                    mp_pose.PoseLandmark.RIGHT_WRIST.value
                ]

                if min(
                    shoulder.visibility, elbow.visibility, wrist.visibility
                ) > 0.5:
                    angle_value = calculate_angle(
                        [shoulder.x, shoulder.y],
                        [elbow.x, elbow.y],
                        [wrist.x, wrist.y],
                    )

                    if angle_value < 90:
                        if self.pushup_stage == "UP":
                            self.pushup_stage = "DOWN"
                        feedback = "Push-up movement detected"

                    elif angle_value > 150:
                        if self.pushup_stage == "DOWN":
                            with stats_lock:
                                stats["pushups"] += 1
                            feedback = "Great! Push-up completed"
                        else:
                            feedback = "Ready for push-up"
                        self.pushup_stage = "UP"
                    else:
                        feedback = "Keep moving steadily"
                else:
                    feedback = "Keep shoulder, elbow and wrist visible"

            mp_drawing.draw_landmarks(
                image,
                results.pose_landmarks,
                mp_pose.POSE_CONNECTIONS,
            )

        # ---------------- UPDATE SHARED DATA ----------------
        with stats_lock:
            stats["status"] = "Camera Active"
            stats["feedback"] = feedback
            stats["knee_angle"] = (
                round(angle_value) if angle_value is not None else None
            )
            squat_count = stats["squats"]
            pushup_count = stats["pushups"]

        # ---------------- CAMERA OVERLAY ----------------
        cv2.rectangle(
            image,
            (10, 10),
            (470, 115),
            (25, 40, 50),
            -1,
        )

        if selected_exercise == "Squat":
            count_text = f"Squats: {squat_count}"
            stage_text = self.squat_stage
        else:
            count_text = f"Push-ups: {pushup_count}"
            stage_text = self.pushup_stage

        cv2.putText(
            image,
            f"{selected_exercise}: {count_text}",
            (22, 43),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 150),
            2,
            cv2.LINE_AA,
        )

        cv2.putText(
            image,
            f"Stage: {stage_text}",
            (22, 72),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 255),
            1,
            cv2.LINE_AA,
        )

        cv2.putText(
            image,
            feedback[:48],
            (22, 98),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        return av.VideoFrame.from_ndarray(image, format="bgr24")


# ---------------- HEADER / NAVIGATION ----------------
st.title("🏆 ATHLETIX AI")
st.subheader("Smart AI-Powered Sports Coaching")
st.markdown("---")

page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "Workout Guide", "About"],
)


# ---------------- EXERCISE SELECTION ----------------
if page == "Dashboard":
    selected_exercise = st.selectbox(
        "🏋️ Select Exercise",
        ["Squat", "Push-up"],
        key="selected_exercise",
    )


# ---------------- DASHBOARD ----------------
if page == "Dashboard":
    st.header("📊 Workout Dashboard")
    st.caption(
        "Start the camera below. Allow camera permission if prompted."
    )

    st.markdown("---")
    st.subheader("📹 Live AI Workout Camera")

    ctx = webrtc_streamer(
        key="athletix_squat_camera",
        video_processor_factory=SquatProcessor,
        media_stream_constraints={
            "video": True,
            "audio": False,
        },
        rtc_configuration={
            "iceServers": [
                {"urls": ["stun:stun.l.google.com:19302"]}
            ]
        },
        async_processing=True,
    )

    # Session tracking
    if (
        ctx.state.playing
        and not st.session_state.get("athletix_session_started", False)
    ):
        with stats_lock:
            stats["sessions"] += 1
            stats["status"] = "Camera Active"
        st.session_state.athletix_session_started = True

    elif not ctx.state.playing:
        st.session_state.athletix_session_started = False
        with stats_lock:
            if stats["status"] == "Camera Active":
                stats["status"] = "Ready"

    # Workout timer start
    if ctx.state.playing:
        if "athletix_workout_start" not in st.session_state:
            st.session_state.athletix_workout_start = datetime.now()
    else:
        if "athletix_workout_start" in st.session_state:
            del st.session_state.athletix_workout_start

    st.markdown("---")
    st.subheader("💬 Live Movement Feedback")

    # Dashboard refresh
    @st.fragment(run_every="1s")
    def live_dashboard():
        with stats_lock:
            squat_count = stats["squats"]
            pushup_count = stats["pushups"]
            session_count = stats["sessions"]
            current_status = stats["status"]
            current_feedback = stats["feedback"]
            knee_angle = stats["knee_angle"]

        col1, col2, col3 = st.columns(3)

        col1.metric("Squats Completed", squat_count)
        col2.metric("Push-ups Completed", pushup_count)
        col3.metric("Workout Sessions", session_count)

        st.metric("Current Status", current_status)

        if (
            "athletix_workout_start" in st.session_state
            and ctx.state.playing
        ):
            elapsed = (
                datetime.now() - st.session_state.athletix_workout_start
            )
            duration_seconds = int(elapsed.total_seconds())
            minutes = duration_seconds // 60
            seconds = duration_seconds % 60
            st.metric("Workout Duration", f"{minutes:02d}:{seconds:02d}")

        st.write(f"**Status:** {current_status}")
        st.write(f"**Feedback:** {current_feedback}")

        st.write(
            "**Tracked angle:** "
            + (
                f"{knee_angle}°"
                if knee_angle is not None
                else "Not available"
            )
        )

        # English voice feedback
        speak_feedback(current_feedback, ctx.state.playing)

        st.caption(
            "Student prototype: angle thresholds provide basic movement "
            "tracking and do not guarantee correct exercise form."
        )

    live_dashboard()

    st.markdown("---")
    st.subheader("🎙️ Talk to ATHLETIX AI")

    with stats_lock:
        voice_squat_count = stats["squats"]
        voice_pushup_count = stats["pushups"]
        voice_status = stats["status"]

    voice_assistant(
        voice_squat_count,
        voice_pushup_count,
        voice_status,
    )

    st.caption(
        "Voice questions supported: hello, how many squats, "
        "how many push-ups, and workout status. "
        "The spoken count is the latest value shown when this voice panel loads."
    )


# ---------------- WORKOUT GUIDE ----------------
elif page == "Workout Guide":
    st.header("🏋️ Workout Guide")

    st.subheader("Squat Tracking")
    st.write("1. Keep your full body visible in the camera.")
    st.write("2. Stand sideways to the camera.")
    st.write("3. Perform the movement at a comfortable pace.")
    st.write("4. The system tracks basic knee-angle changes.")

    st.subheader("Push-up Tracking")
    st.write("1. Keep your upper body visible in the camera.")
    st.write("2. Position yourself sideways to the camera.")
    st.write("3. Move at a comfortable, controlled pace.")
    st.write("4. The system tracks basic elbow-angle changes.")

    st.caption(
        "Stop if you feel pain or discomfort. "
        "This student prototype is not a substitute for professional coaching."
    )


# ---------------- ABOUT ----------------
elif page == "About":
    st.header("ℹ️ About ATHLETIX AI")

    st.write(
        "ATHLETIX AI is a Smart AI-Powered Sports Coaching student project."
    )

    st.subheader("Technologies Used")
    st.write(
        "- Python\n"
        "- OpenCV\n"
        "- MediaPipe\n"
        "- NumPy\n"
        "- Streamlit\n"
        "- Streamlit-WebRTC\n"
        "- Browser Text-to-Speech\n"
        "- Browser Speech Recognition"
    )
