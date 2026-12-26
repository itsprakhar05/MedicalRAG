import os
from datetime import datetime, timedelta, timezone
import jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from src.db.connection import get_pool

pwd = CryptContext(schemes=['bcrypt'], deprecated='auto')
bearer = HTTPBearer(auto_error=False)

def secret():
    value = os.getenv('JWT_SECRET_KEY', '')
    if len(value) < 32:
        raise RuntimeError('Set JWT_SECRET_KEY to a random secret of at least 32 characters')
    return value

def issue_token(user_id):
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub': str(user_id), 'iat': now, 'exp': now + timedelta(hours=1)}, secret(), algorithm='HS256')

def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    error = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid or expired credentials', headers={'WWW-Authenticate': 'Bearer'})
    if credentials is None:
        raise error
    try:
        payload = jwt.decode(credentials.credentials, secret(), algorithms=['HS256'], options={'require': ['sub', 'exp', 'iat']})
        user_id = int(payload['sub'])
    except (jwt.InvalidTokenError, ValueError, KeyError, TypeError):
        raise error
    with get_pool().connection() as conn:
        user = conn.execute('SELECT id, username FROM users WHERE id=%s AND is_active=TRUE', (user_id,)).fetchone()
    if not user:
        raise error
    return user
