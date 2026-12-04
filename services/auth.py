import hmac
import streamlit as st

def authenticate(settings):
    if not settings.password:
        if settings.require_password:
            st.error("Access is locked. Configure APP_PASSWORD before deployment.")
            st.stop()
        return
    if st.session_state.get("authenticated"):
        with st.sidebar:
            if st.button("Sign out"):
                st.session_state.clear()
                st.rerun()
        return
    st.title("Sketch Studio")
    with st.form("login"):
        entered = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Unlock studio")
    if submitted:
        if hmac.compare_digest(entered.encode(), settings.password.encode()):
            st.session_state.authenticated = True
            st.rerun()
        st.error("Incorrect password.")
    st.stop()
