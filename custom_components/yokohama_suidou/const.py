"""Constants for the Yokohama Suidou integration."""

from datetime import timedelta

DOMAIN = "yokohama_suidou"

CONF_LOGIN_ID = "login_id"
CONF_CUSTOMER_NUMBER = "customer_number"
# Set when the site refuses the stored login. The site locks an account after 9 wrong
# passwords in a row, so a refused login is never sent again, not even after a restart.
CONF_LOGIN_REJECTED = "login_rejected"

# The coordinator wakes every POLL_INTERVAL but only contacts the site when the last good
# check is older than CHECK_INTERVAL, which works out at one sign-in a day.
POLL_INTERVAL = timedelta(hours=6)
CHECK_INTERVAL = timedelta(hours=20)
# The shortest gap between two attempts, so restarts and setup retries cannot hammer the site.
RETRY_INTERVAL = timedelta(hours=1)
