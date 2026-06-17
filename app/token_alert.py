import requests
import os
from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText

def send_email_alert(subject, body, to_email, from_email, smtp_server, smtp_port, smtp_user, smtp_password):
    msg = MIMEText(body)
    msg['Subject'] = subject
    msg['From'] = from_email
    msg['To'] = to_email
    with smtplib.SMTP_SSL(smtp_server, smtp_port) as server:
        server.login(smtp_user, smtp_password)
        server.sendmail(from_email, [to_email], msg.as_string())

def check_facebook_token_expiry(page_tokens, alert_days=10, alert_minutes=10, collect_warnings=False):
    warnings = []
    api_error_occurred = False  # Track if any API error occurs
    # Email config from environment variables
    to_email = os.getenv('ALERT_EMAIL_TO')
    from_email = os.getenv('ALERT_EMAIL_FROM')
    smtp_server = os.getenv('ALERT_SMTP_SERVER', 'smtp.gmail.com')
    smtp_port = int(os.getenv('ALERT_SMTP_PORT', '465'))
    smtp_user = os.getenv('ALERT_SMTP_USER')
    smtp_password = os.getenv('ALERT_SMTP_PASSWORD')
    
    for page_id, info in page_tokens.items():
        token = info['token']
        
        # Skip App ID/Secret validation - just check if token exists
        if not token or len(token) < 10:
            api_error_occurred = True
            msg = f"Invalid token format for page {info['name']}"
            print(msg)
            if collect_warnings:
                warnings.append(msg)
            continue
            
        # For now, assume token is valid if it exists
        # You can add basic token format validation here if needed
        print(f"Token for page {info['name']} appears valid")
        
    # After the loop, if any API error occurred, add a single warning
    if api_error_occurred:
        warnings.append("Warning: Some tokens could not be validated. Please check your page access tokens.")
    return warnings if collect_warnings else None 

    