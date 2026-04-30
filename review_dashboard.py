import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
from collections import Counter
import re
import os

# --- CONFIGURATION ---
st.set_page_config(page_title="Review Dashboard", layout="wide", page_icon="📊")

# Brutalist CSS - Black background, white text
st.markdown("""
<style>
    .stApp {
        background-color: #000;
        color: #fff;
    }
    h1, h2, h3, h4, h5, h6 {
        color: #fff !important;
        font-weight: 900 !important;
        text-transform: uppercase;
        letter-spacing: -1px;
    }
    .stMetric {
        background-color: #111;
        padding: 20px;
        border: 2px solid #333;
    }
    .stMetric label {
        color: #fbff08 !important;
        font-weight: 900 !important;
        text-transform: uppercase;
    }
    .stMetric .metric-value {
        color: #fff !important;
        font-size: 2.5rem !important;
        font-weight: 900 !important;
    }
    .dataframe {
        background-color: #000 !important;
        color: #fff !important;
        border: 2px solid #333 !important;
    }
    table {
        background-color: #000 !important;
        color: #fff !important;
    }
    th {
        background-color: #111 !important;
        color: #fbff08 !important;
        font-weight: 900 !important;
        text-transform: uppercase;
    }
    td {
        color: #fff !important;
        border-bottom: 1px solid #333 !important;
    }
    .stTabs [data-baseweb="tab-list"] {
        background-color: #000;
        border-bottom: 2px solid #fbff08;
    }
    .stTabs [data-baseweb="tab"] {
        color: #fff;
        font-weight: 900;
        text-transform: uppercase;
    }
    .stTabs [aria-selected="true"] {
        background-color: #fbff08;
        color: #000;
    }
    .positive { color: #00ff00 !important; }
    .negative { color: #ff0000 !important; }
    .neutral { color: #fbff08 !important; }
    .reply-box {
        background-color: #111;
        border: 2px solid #fbff08;
        padding: 20px;
        border-radius: 4px;
        color: #fff;
        font-size: 1rem;
        line-height: 1.6;
        white-space: pre-wrap;
    }
    .stTextArea textarea {
        background-color: #111 !important;
        color: #fff !important;
        border: 2px solid #333 !important;
    }
    .stSelectbox div {
        background-color: #111 !important;
        color: #fff !important;
    }
</style>
""", unsafe_allow_html=True)


# --- SENTIMENT ANALYSIS ---
def analyze_sentiment(text):
    if not text or pd.isna(text):
        return "neutral"
    text = text.lower()
    positive_words = ['excellent', 'great', 'amazing', 'fantastic', 'brilliant', 'professional',
                      'friendly', 'helpful', 'recommend', 'best', 'perfect', 'wonderful',
                      'outstanding', 'superb', 'thank', 'love', 'caring', 'gentle']
    negative_words = ['terrible', 'awful', 'horrible', 'worst', 'rude', 'unprofessional',
                      'painful', 'disaster', 'disgrace', 'avoid', 'never', 'appalling',
                      'useless', 'incompetent', 'negligent', 'killed', 'died', 'death']
    positive_count = sum(1 for word in positive_words if word in text)
    negative_count = sum(1 for word in negative_words if word in text)
    if negative_count > positive_count:
        return "negative"
    elif positive_count > negative_count:
        return "positive"
    else:
        return "neutral"


# --- EXTRACT KEYWORDS/HOTSPOTS ---
def extract_hotspots(reviews_df, min_mentions=2):
    stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
                  'of', 'with', 'is', 'was', 'are', 'were', 'been', 'be', 'have', 'has',
                  'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should', 'may',
                  'my', 'i', 'me', 'we', 'you', 'he', 'she', 'it', 'they', 'them', 'this',
                  'that', 'these', 'those', 'very', 'really', 'just', 'so', 'get', 'got'}
    all_words = []
    for text in reviews_df['review_text'].dropna():
        words = re.findall(r'\b[a-z]+\b', text.lower())
        words = [w for w in words if w not in stop_words and len(w) > 3]
        all_words.extend(words)
    word_counts = Counter(all_words)
    hotspots = {word: count for word, count in word_counts.items() if count >= min_mentions}
    hotspots = dict(sorted(hotspots.items(), key=lambda x: x[1], reverse=True))
    return hotspots


# --- EXTRACT SUCCESSES ---
def extract_successes(reviews_df, min_percentage=15, min_mentions=2):
    positive_reviews = reviews_df[reviews_df['sentiment'] == 'positive']
    if len(positive_reviews) == 0:
        return {}
    all_words = []
    for text in positive_reviews['review_text'].dropna():
        words = re.findall(r'\b[a-z]+\b', text.lower())
        all_words.extend(words)
    word_counts = Counter(all_words)
    total_positive = len(positive_reviews)
    successes = {}
    for word, count in word_counts.items():
        percentage = (count / total_positive) * 100
        if percentage >= min_percentage and count >= min_mentions and len(word) > 3:
            successes[word] = {'count': count, 'percentage': round(percentage, 1)}
    successes = dict(sorted(successes.items(), key=lambda x: x[1]['percentage'], reverse=True))
    return successes


# --- LOAD GUIDELINES ---
def load_guidelines():
    """Load guidelines from file, fallback to default if not found"""
    if os.path.exists('guidelines.txt'):
        with open('guidelines.txt', 'r') as f:
            return f.read()
    else:
        return """You are writing responses to dental reviews on behalf of a UK dental practice.

CRITICAL RULES - GDPR & GDC COMPLIANCE:
1. NEVER confirm or deny the reviewer is a patient
2. NEVER mention clinical details, treatments, dates, or appointment information
3. NEVER include the reviewer's full name in your response
4. Always invite the person to contact the practice directly and privately
5. Never be defensive or confrontational
6. Keep responses to 4-5 sentences maximum
7. Thank the reviewer for their feedback
8. For negative reviews: empathise first, explain nothing publicly, invite private contact
9. Never offer discounts or incentives to change a review
10. Sound human and warm, not corporate or scripted"""


# --- GENERATE REPLY VIA CLAUDE API ---
def generate_reply(review_text, rating, platform, practice_name, contact_info, api_key, guidelines):
    """Call Claude API to generate a compliant review response"""

    sentiment = "positive" if rating >= 4 else "negative" if rating <= 2 else "neutral"

    prompt = f"""You are writing a review response for {practice_name}, a UK dental practice.

GUIDELINES YOU MUST FOLLOW:
{guidelines}

REVIEW DETAILS:
- Platform: {platform}
- Star Rating: {rating}/5
- Sentiment: {sentiment}
- Review Text: {review_text}

PRACTICE CONTACT: {contact_info}

Write a single, compliant response to this review. Do not add any explanation or commentary - just the response itself."""

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json"
    }

    body = {
        "model": "claude-sonnet-4-6",
        "max_tokens": 300,
        "messages": [{"role": "user", "content": prompt}]
    }

    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers,
            json=body,
            timeout=30
        )
        response.raise_for_status()
        return response.json()['content'][0]['text'], None
    except requests.exceptions.RequestException as e:
        return None, str(e)


# --- MOCK DATA ---
def fetch_google_reviews(business_id):
    return pd.DataFrame([
        {'platform': 'Google', 'date': '2026-01-20', 'rating': 5, 'reviewer': 'Sarah M',
         'review_text': 'Excellent service, very professional staff. The dentist was gentle and explained everything clearly.'},
        {'platform': 'Google', 'date': '2026-01-18', 'rating': 1, 'reviewer': 'John D',
         'review_text': 'Terrible experience. Rude receptionist and the treatment was painful. Would not recommend.'},
        {'platform': 'Google', 'date': '2026-01-15', 'rating': 4, 'reviewer': 'Emma L',
         'review_text': 'Good service overall. The dentist was professional but the waiting time was long.'},
        {'platform': 'Google', 'date': '2026-01-10', 'rating': 5, 'reviewer': 'Mike P',
         'review_text': 'Amazing practice! Friendly staff and the dentist was brilliant. Highly recommend.'},
        {'platform': 'Google', 'date': '2025-12-28', 'rating': 2, 'reviewer': 'Lisa K',
         'review_text': 'Unprofessional receptionist. The dentist was okay but the overall experience was poor.'},
        {'platform': 'Google', 'date': '2025-12-20', 'rating': 5, 'reviewer': 'David R',
         'review_text': 'Fantastic service. Professional and caring staff. The dentist was gentle and thorough.'},
    ])

def fetch_trustpilot_reviews(business_name):
    return pd.DataFrame([
        {'platform': 'Trustpilot', 'date': '2026-01-22', 'rating': 5, 'reviewer': 'Jane S',
         'review_text': 'Outstanding service. The team was professional and friendly. Highly recommend this practice.'},
        {'platform': 'Trustpilot', 'date': '2026-01-12', 'rating': 4, 'reviewer': 'Tom B',
         'review_text': 'Good experience. Professional staff and the dentist explained everything well.'},
        {'platform': 'Trustpilot', 'date': '2025-12-15', 'rating': 5, 'reviewer': 'Rachel W',
         'review_text': 'Brilliant practice! Friendly receptionist and the dentist was gentle and caring.'},
    ])

def fetch_facebook_reviews(page_id):
    return pd.DataFrame([
        {'platform': 'Facebook', 'date': '2026-01-19', 'rating': 5, 'reviewer': 'Chris H',
         'review_text': 'Great dentist, very gentle and professional. The staff were friendly and helpful.'},
        {'platform': 'Facebook', 'date': '2026-01-08', 'rating': 3, 'reviewer': 'Anna T',
         'review_text': 'Okay service. The dentist was professional but the receptionist was a bit rude.'},
        {'platform': 'Facebook', 'date': '2025-12-25', 'rating': 1, 'reviewer': 'Paul M',
         'review_text': 'Awful experience. Unprofessional staff and the treatment was painful. Never going back.'},
    ])

def fetch_x_reviews(handle):
    return pd.DataFrame([
        {'platform': 'X', 'date': '2026-01-21', 'rating': 5, 'reviewer': '@sarahsmith',
         'review_text': 'Just had a brilliant experience at the dentist. Professional and gentle!'},
        {'platform': 'X', 'date': '2026-01-14', 'rating': 2, 'reviewer': '@johndoe123',
         'review_text': 'Not impressed with the receptionist at my dentist. Rude and unhelpful.'},
    ])


# --- MAIN DASHBOARD ---
st.title("📊 REVIEW DASHBOARD")
st.markdown("**MULTI-PLATFORM REPUTATION MONITORING**")

# Sidebar
with st.sidebar:
    st.header("⚙️ CONFIGURATION")
    business_name = st.text_input("Business Name", value="Smith Dental Practice")
    contact_info = st.text_input("Contact Info (for replies)", value="0161 000 0000 or hello@smithdental.co.uk")

    st.markdown("---")
    st.subheader("Platform IDs")
    google_id = st.text_input("Google Business ID", value="demo_google_id")
    trustpilot_name = st.text_input("Trustpilot Business Name", value="smith-dental")
    facebook_id = st.text_input("Facebook Page ID", value="demo_fb_id")
    x_handle = st.text_input("X/Twitter Handle", value="@smithdental")

    st.markdown("---")
    st.subheader("API Settings")
    api_key = st.text_input("Anthropic API Key", type="password", placeholder="sk-ant-...")

    st.markdown("---")
    fetch_button = st.button("🔄 FETCH ALL REVIEWS", use_container_width=True)

# Fetch reviews
if fetch_button or 'reviews_df' not in st.session_state:
    with st.spinner("Fetching reviews from all platforms..."):
        google_df = fetch_google_reviews(google_id)
        trustpilot_df = fetch_trustpilot_reviews(trustpilot_name)
        facebook_df = fetch_facebook_reviews(facebook_id)
        x_df = fetch_x_reviews(x_handle)
        all_reviews = pd.concat([google_df, trustpilot_df, facebook_df, x_df], ignore_index=True)
        all_reviews['date'] = pd.to_datetime(all_reviews['date'])
        all_reviews['sentiment'] = all_reviews['review_text'].apply(analyze_sentiment)
        st.session_state['reviews_df'] = all_reviews
        st.success(f"✅ Fetched {len(all_reviews)} reviews from {all_reviews['platform'].nunique()} platforms")

# Main tabs
tab1, tab2 = st.tabs(["📊 DASHBOARD", "✍️ REPLY GENERATOR"])

# ================================================================
# TAB 1 - DASHBOARD
# ================================================================
with tab1:
    if 'reviews_df' in st.session_state:
        df = st.session_state['reviews_df']

        today = datetime.now()
        current_month_start = today.replace(day=1)
        last_month_start = (current_month_start - timedelta(days=1)).replace(day=1)
        last_month_end = current_month_start - timedelta(days=1)

        current_month_reviews = df[df['date'] >= current_month_start]
        last_month_reviews = df[(df['date'] >= last_month_start) & (df['date'] <= last_month_end)]

        st.markdown("---")
        st.header("KEY METRICS")
        col1, col2, col3, col4, col5 = st.columns(5)

        total_reviews = len(df)
        avg_score = df['rating'].mean()
        monthly_total = len(current_month_reviews)
        annual_total = len(df[df['date'] >= (today - timedelta(days=365))])
        platforms = df['platform'].nunique()

        with col1: st.metric("TOTAL REVIEWS", total_reviews)
        with col2: st.metric("AVERAGE SCORE", f"{avg_score:.2f}/5")
        with col3: st.metric("THIS MONTH", monthly_total)
        with col4: st.metric("ANNUAL TOTAL", annual_total)
        with col5: st.metric("PLATFORMS", platforms)

        st.markdown("---")
        st.header("SENTIMENT ANALYSIS")
        col1, col2, col3 = st.columns(3)
        sentiment_counts = df['sentiment'].value_counts()
        positive = sentiment_counts.get('positive', 0)
        neutral = sentiment_counts.get('neutral', 0)
        negative = sentiment_counts.get('negative', 0)
        positive_pct = (positive / len(df) * 100) if len(df) > 0 else 0
        neutral_pct = (neutral / len(df) * 100) if len(df) > 0 else 0
        negative_pct = (negative / len(df) * 100) if len(df) > 0 else 0

        with col1: st.metric("POSITIVE", f"{positive} ({positive_pct:.1f}%)")
        with col2: st.metric("NEUTRAL", f"{neutral} ({neutral_pct:.1f}%)")
        with col3: st.metric("NEGATIVE", f"{negative} ({negative_pct:.1f}%)")

        st.markdown("---")
        st.header("PLATFORM BREAKDOWN")
        platform_stats = df.groupby('platform').agg({'rating': 'mean', 'review_text': 'count'}).round(2)
        platform_stats.columns = ['Average Score', 'Review Count']
        platform_stats = platform_stats.sort_values('Review Count', ascending=False)
        st.dataframe(platform_stats, use_container_width=True)

        st.markdown("---")
        st.header("🔥 HOTSPOTS - THIS MONTH")
        current_hotspots = {}
        if len(current_month_reviews) > 0:
            current_hotspots = extract_hotspots(current_month_reviews, min_mentions=2)
            if current_hotspots:
                hotspot_df = pd.DataFrame([{'Word/Phrase': w, 'Mentions': c} for w, c in list(current_hotspots.items())[:10]])
                st.dataframe(hotspot_df, use_container_width=True, hide_index=True)
            else:
                st.info("No recurring themes this month")
        else:
            st.info("No reviews this month yet")

        st.markdown("---")
        st.header("📋 LAST MONTH'S HOTSPOTS")
        last_month_hotspots = {}
        if len(last_month_reviews) > 0:
            last_month_hotspots = extract_hotspots(last_month_reviews, min_mentions=2)
            if last_month_hotspots:
                last_hotspot_df = pd.DataFrame([{'Word/Phrase': w, 'Mentions': c} for w, c in list(last_month_hotspots.items())[:10]])
                st.dataframe(last_hotspot_df, use_container_width=True, hide_index=True)
            else:
                st.info("No recurring themes last month")
        else:
            st.info("No reviews last month")

        st.markdown("---")
        st.header("✅ SUCCESSES")
        successes = extract_successes(df, min_percentage=15, min_mentions=2)
        if successes:
            success_df = pd.DataFrame([{'Strength': w, 'Mentions': d['count'], 'Percentage': f"{d['percentage']}%"} for w, d in list(successes.items())[:10]])
            st.dataframe(success_df, use_container_width=True, hide_index=True)
        else:
            st.info("No consistent positive patterns identified yet")

        st.markdown("---")
        st.header("RECENT REVIEWS")
        recent_df = df.sort_values('date', ascending=False).head(20)[['date', 'platform', 'rating', 'reviewer', 'sentiment', 'review_text']].copy()
        recent_df['date'] = recent_df['date'].dt.strftime('%Y-%m-%d')
        st.dataframe(recent_df, use_container_width=True, hide_index=True, height=600)

        st.markdown("---")
        st.header("EXPORT DATA")
        col1, col2 = st.columns(2)
        with col1:
            csv = df.to_csv(index=False).encode('utf-8')
            st.download_button("📄 DOWNLOAD FULL DATA (CSV)", csv, f"{business_name}_reviews_{today.strftime('%Y%m%d')}.csv", "text/csv", use_container_width=True)
        with col2:
            report = f"""REVIEW DASHBOARD REPORT
{business_name}
Generated: {today.strftime('%Y-%m-%d %H:%M')}
═══════════════════════════════════════════════════
KEY METRICS
- Total Reviews: {total_reviews}
- Average Score: {avg_score:.2f}/5
- This Month: {monthly_total}
- Annual Total: {annual_total}
- Platforms Monitored: {platforms}

SENTIMENT BREAKDOWN
- Positive: {positive} ({positive_pct:.1f}%)
- Neutral: {neutral} ({neutral_pct:.1f}%)
- Negative: {negative} ({negative_pct:.1f}%)

PLATFORM PERFORMANCE
{platform_stats.to_string()}

HOTSPOTS THIS MONTH
""" + '\n'.join([f"• {word}: {count} mentions" for word, count in list(current_hotspots.items())[:10]]) + """

SUCCESSES (POSITIVE MENTIONS)
""" + '\n'.join([f"• {word}: {data['count']} mentions ({data['percentage']}%)" for word, data in list(successes.items())[:10]]) + """
═══════════════════════════════════════════════════
Generated by Review Responder Dashboard
"""
            st.download_button("📊 DOWNLOAD SUMMARY REPORT (TXT)", report, f"{business_name}_report_{today.strftime('%Y%m%d')}.txt", use_container_width=True)
    else:
        st.info("⚠️ Click 'FETCH ALL REVIEWS' in the sidebar to load data")


# ================================================================
# TAB 2 - REPLY GENERATOR
# ================================================================
with tab2:
    st.header("✍️ REPLY GENERATOR")
    st.markdown("*GDC & GDPR compliant responses — paste a review, get a reply*")

    guidelines = load_guidelines()

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("INPUT")

        # Option to pick from loaded reviews or paste manually
        input_method = st.radio("Review source", ["Paste manually", "Pick from loaded reviews"], horizontal=True)

        if input_method == "Pick from loaded reviews" and 'reviews_df' in st.session_state:
            df = st.session_state['reviews_df']
            df_display = df.sort_values('date', ascending=False).copy()
            df_display['label'] = df_display.apply(lambda r: f"[{r['platform']}] ⭐{r['rating']} - {r['reviewer']}: {r['review_text'][:60]}...", axis=1)

            selected_label = st.selectbox("Select a review", df_display['label'].tolist())
            selected_row = df_display[df_display['label'] == selected_label].iloc[0]

            review_text = selected_row['review_text']
            rating = int(selected_row['rating'])
            platform = selected_row['platform']

            st.text_area("Review text", value=review_text, height=120, disabled=True)
            st.write(f"**Platform:** {platform} | **Rating:** {'⭐' * rating}")

        else:
            review_text = st.text_area("Paste review here", placeholder="Paste the review you want to respond to...", height=150)
            col_r, col_p = st.columns(2)
            with col_r:
                rating = st.slider("Star rating", 1, 5, 3)
            with col_p:
                platform = st.selectbox("Platform", ["Google", "Trustpilot", "Facebook", "X", "Other"])

        st.markdown("---")

        # Guidelines status
        if os.path.exists('guidelines.txt'):
            st.success("✅ guidelines.txt loaded")
        else:
            st.warning("⚠️ No guidelines.txt found — using built-in defaults")

        with st.expander("View active guidelines"):
            st.text(guidelines)

        st.markdown("---")

        generate_btn = st.button("🤖 GENERATE REPLY", use_container_width=True, type="primary")

    with col2:
        st.subheader("GENERATED REPLY")

        if generate_btn:
            if not review_text or review_text.strip() == "":
                st.error("Please enter a review first")
            elif not api_key or api_key.strip() == "":
                st.error("Please enter your Anthropic API key in the sidebar")
            else:
                with st.spinner("Generating compliant response..."):
                    reply, error = generate_reply(
                        review_text=review_text,
                        rating=rating,
                        platform=platform,
                        practice_name=business_name,
                        contact_info=contact_info,
                        api_key=api_key,
                        guidelines=guidelines
                    )

                if error:
                    st.error(f"API error: {error}")
                else:
                    st.session_state['last_reply'] = reply
                    st.session_state['last_review'] = review_text

        if 'last_reply' in st.session_state:
            st.markdown(f'<div class="reply-box">{st.session_state["last_reply"]}</div>', unsafe_allow_html=True)

            st.markdown("---")
            col_copy, col_regen = st.columns(2)

            with col_copy:
                st.download_button(
                    "📋 DOWNLOAD REPLY",
                    st.session_state['last_reply'],
                    file_name="reply.txt",
                    use_container_width=True
                )

            with col_regen:
                if st.button("🔄 REGENERATE", use_container_width=True):
                    if api_key and review_text:
                        with st.spinner("Regenerating..."):
                            reply, error = generate_reply(
                                review_text=st.session_state.get('last_review', review_text),
                                rating=rating,
                                platform=platform,
                                practice_name=business_name,
                                contact_info=contact_info,
                                api_key=api_key,
                                guidelines=guidelines
                            )
                        if not error:
                            st.session_state['last_reply'] = reply
                            st.rerun()

            st.markdown("---")
            st.caption("Always review before posting. You are responsible for all public responses.")

        else:
            st.markdown("""
            <div style="border: 2px dashed #333; padding: 40px; text-align: center; color: #555;">
                <p style="font-size: 1.2rem;">Reply will appear here</p>
                <p>Paste a review and click GENERATE REPLY</p>
            </div>
            """, unsafe_allow_html=True)

    # Batch mode section
    st.markdown("---")
    st.header("📦 BATCH MODE")
    st.markdown("*Generate replies for multiple reviews at once*")

    if 'reviews_df' in st.session_state:
        df = st.session_state['reviews_df']

        col1, col2, col3 = st.columns(3)
        with col1:
            batch_filter = st.selectbox("Filter reviews", ["All reviews", "Negative only (1-2 stars)", "Unanswered (all)"])
        with col2:
            batch_limit = st.number_input("Max reviews to process", min_value=1, max_value=20, value=5)
        with col3:
            st.markdown("<br>", unsafe_allow_html=True)
            batch_btn = st.button("🚀 GENERATE BATCH REPLIES", use_container_width=True)

        if batch_btn:
            if not api_key or api_key.strip() == "":
                st.error("Please enter your Anthropic API key in the sidebar")
            else:
                batch_df = df.copy()
                if batch_filter == "Negative only (1-2 stars)":
                    batch_df = batch_df[batch_df['rating'] <= 2]

                batch_df = batch_df.sort_values('date', ascending=False).head(int(batch_limit))

                results = []
                progress = st.progress(0)

                for i, (_, row) in enumerate(batch_df.iterrows()):
                    reply, error = generate_reply(
                        review_text=row['review_text'],
                        rating=int(row['rating']),
                        platform=row['platform'],
                        practice_name=business_name,
                        contact_info=contact_info,
                        api_key=api_key,
                        guidelines=guidelines
                    )
                    results.append({
                        'Date': str(row['date'])[:10],
                        'Platform': row['platform'],
                        'Rating': row['rating'],
                        'Reviewer': row['reviewer'],
                        'Original Review': row['review_text'],
                        'Generated Reply': reply if reply else f"ERROR: {error}"
                    })
                    progress.progress((i + 1) / len(batch_df))

                results_df = pd.DataFrame(results)
                st.success(f"✅ Generated {len(results)} replies")
                st.dataframe(results_df, use_container_width=True, hide_index=True, height=400)

                # Download batch results
                batch_csv = results_df.to_csv(index=False).encode('utf-8')
                st.download_button(
                    "📄 DOWNLOAD BATCH REPLIES (CSV)",
                    batch_csv,
                    f"{business_name}_batch_replies_{datetime.now().strftime('%Y%m%d')}.csv",
                    "text/csv",
                    use_container_width=True
                )
    else:
        st.info("Load reviews first using the sidebar button")

# Footer
st.markdown("---")
st.markdown("**REVIEW RESPONDER DASHBOARD** | Multi-Platform Reputation Monitoring")
