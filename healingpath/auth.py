"""Opaque backend sessions, trusted-Origin CSRF and owner-only profiles."""
import hashlib
import os
import secrets
from datetime import timedelta
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictStr, StrictInt, field_validator
from sqlalchemy import select, update, delete
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from .database import get_db
from .db_models import User, Profile, AuthSession, now
from .passwords import hasher, hash_password, verify, dummy_hash

router = APIRouter(prefix='/api')
DB = Annotated[Session, Depends(get_db)]
Password = Annotated[StrictStr, Field(min_length=10, max_length=128)]


def secure():return os.getenv('HEALINGPATH_COOKIE_SECURE','true').lower() != 'false'
def cookie_name():return '__Host-healingpath' if secure() else 'healingpath-dev'
def digest(value):return hashlib.sha256(value.encode()).digest()
def fail(code=403, message='request_rejected'):raise HTTPException(code, message, headers={'Cache-Control':'no-store'})


def trusted_origins():
    defaults='http://localhost:5500,http://127.0.0.1:5500'
    return {v.strip() for v in os.getenv('HEALINGPATH_TRUSTED_ORIGINS',defaults).split(',') if v.strip().startswith(('http://','https://')) and '*' not in v}


def current(request, db, required=False):
    token=request.cookies.get(cookie_name(),'')
    row=db.scalar(select(AuthSession).where(AuthSession.token_digest==digest(token))) if 20<=len(token)<=100 else None
    time=now()
    if row and (row.expires_at<=time or row.last_seen_at+timedelta(minutes=30)<=time or row.created_at+timedelta(hours=8)<=time):
        db.delete(row);db.commit();row=None
    if required and (not row or not row.user_id):fail(401,'authentication_required')
    if row and row.last_seen_at+timedelta(minutes=1)<time:
        row.last_seen_at=time;db.commit()
    return row


def csrf(request, db, required=False):
    if request.headers.get('origin') not in trusted_origins():fail()
    row=current(request,db,required)
    supplied=request.headers.get('x-csrf-token','')
    if not row or not secrets.compare_digest(supplied.encode(),row.csrf_secret.hex().encode()):fail()
    return row


def rotate(db,response,old=None,user_id=None):
    if old:db.delete(old)
    raw=secrets.token_urlsafe(32);time=now()
    row=AuthSession(user_id=user_id,token_digest=digest(raw),csrf_secret=secrets.token_bytes(32),created_at=time,last_seen_at=time,expires_at=time+timedelta(hours=8) if user_id else time+timedelta(minutes=10))
    db.add(row)
    response.set_cookie(cookie_name(),raw,httponly=True,secure=secure(),samesite='lax',path='/')
    return row


class Closed(BaseModel):model_config=ConfigDict(extra='forbid')
class ProfileInput(Closed):
    green_pref: Annotated[float,Field(strict=True,ge=0,le=1,allow_inf_nan=False)]
    water_pref: Annotated[float,Field(strict=True,ge=0,le=1,allow_inf_nan=False)]
    open_pref: Annotated[float,Field(strict=True,ge=0,le=1,allow_inf_nan=False)]
    max_accept_min: Annotated[float,Field(strict=True,gt=0,allow_inf_nan=False)]
    transport_mode: Literal['walk','bicycle','public_transport','car']
class Registration(Closed):
    participant_username: Annotated[StrictStr,Field(min_length=3,max_length=32,pattern=r'^[a-z0-9][a-z0-9_-]*$')]
    password: Password
    initial_profile: ProfileInput
    consent_version: Annotated[StrictStr,Field(min_length=1,max_length=40,pattern=r'.*\S.*')]
    @field_validator('participant_username',mode='before')
    @classmethod
    def normalize_username(cls,value):
        return value.strip().lower() if isinstance(value,str) else value
class Login(Closed):
    participant_username: Annotated[StrictStr,Field(min_length=1,max_length=32)]
    password: Password
class Confirmation(Closed):password: Password
class ProfileUpdate(ProfileInput):expected_revision: Annotated[StrictInt,Field(ge=1)]


def safe_profile(row):return {k:getattr(row,k) for k in ('green_pref','water_pref','open_pref','max_accept_min','transport_mode','revision')}
def identity(user):return {'authenticated':True,'participant_username':user.participant_username}


@router.get('/auth/csrf')
def bootstrap(request:Request,response:Response,db:DB):
    response.headers['Cache-Control']='no-store'
    row=current(request,db)
    if not row:row=rotate(db,response);db.commit()
    return {'csrf_token':row.csrf_secret.hex()}


@router.post('/auth/register')
def register(body:Registration,request:Request,response:Response,db:DB):
    csrf(request,db)
    if db.scalar(select(User.id).where(User.participant_username==body.participant_username)):
        fail(409,'username_unavailable')
    db.rollback()  # Return the connection before expensive password work.
    encoded=hash_password(body.password)
    # Revalidate CSRF after password work; the unique constraint handles races.
    old=csrf(request,db)
    user=User(participant_username=body.participant_username,password_hash=encoded,consent_version=body.consent_version)
    try:
        db.add(user);db.flush()
        profile=Profile(user_id=user.id,**body.initial_profile.model_dump());db.add(profile)
        rotate(db,response,old,user.id);db.commit()
    except IntegrityError:
        db.rollback();fail(409,'username_unavailable')
    except SQLAlchemyError:
        db.rollback();fail(503,'registration_unavailable')
    response.headers['Cache-Control']='no-store'
    return {**identity(user),'profile':safe_profile(profile)}


@router.post('/auth/login')
def login(body:Login,request:Request,response:Response,db:DB):
    csrf(request,db)
    user=db.scalar(select(User).where(User.participant_username==body.participant_username.strip().lower()))
    user_id,encoded=(user.id,user.password_hash) if user else (None,dummy_hash)
    db.rollback()
    valid=verify(encoded,body.password)
    if not user_id or not valid:fail(401,'invalid_credentials')
    replacement=hash_password(body.password) if hasher.check_needs_rehash(encoded) else None
    old=csrf(request,db)
    user=db.get(User,user_id,populate_existing=True)
    if not user or user.password_hash!=encoded:fail(401,'invalid_credentials')
    if replacement:user.password_hash=replacement
    rotate(db,response,old,user.id);db.commit();response.headers['Cache-Control']='no-store'
    return identity(user)


@router.post('/auth/logout')
def logout(request:Request,response:Response,db:DB):
    row=csrf(request,db);db.delete(row);db.commit()
    response.delete_cookie(cookie_name(),path='/',secure=secure(),httponly=True,samesite='lax')
    response.headers['Cache-Control']='no-store';return {'authenticated':False}


@router.get('/auth/me')
def me(request:Request,response:Response,db:DB):
    row=current(request,db,True);response.headers['Cache-Control']='no-store'
    return identity(db.get(User,row.user_id))


@router.delete('/auth/me')
def remove(body:Confirmation,request:Request,response:Response,db:DB):
    row=csrf(request,db,True);user=db.get(User,row.user_id)
    user_id,encoded=user.id,user.password_hash
    db.rollback()
    if not verify(encoded,body.password):fail(401,'invalid_credentials')
    row=csrf(request,db,True);user=db.get(User,user_id,populate_existing=True)
    if row.user_id!=user_id or not user or user.password_hash!=encoded:fail(401,'invalid_credentials')
    db.execute(delete(User).where(User.id==user.id));db.commit()
    response.delete_cookie(cookie_name(),path='/',secure=secure(),httponly=True,samesite='lax')
    response.headers['Cache-Control']='no-store';return {'deleted':True}


@router.get('/profile')
def profile(request:Request,response:Response,db:DB):
    row=current(request,db,True);response.headers['Cache-Control']='no-store';return safe_profile(db.get(Profile,row.user_id))


@router.put('/profile')
def update_profile(body:ProfileUpdate,request:Request,response:Response,db:DB):
    from .personalization import lock_state,manual_profile_reset
    row=csrf(request,db,True)
    learning=lock_state(db,row.user_id)
    previous=safe_profile(db.get(Profile,row.user_id,populate_existing=True))
    changed=db.execute(update(Profile).where(Profile.user_id==row.user_id,Profile.revision==body.expected_revision).values(**body.model_dump(exclude={'expected_revision'}),revision=Profile.revision+1,updated_at=now()))
    if changed.rowcount!=1:db.rollback();fail(409,'revision_conflict')
    manual_profile_reset(db,learning,previous,body.model_dump(),previous['revision']+1)
    try:db.commit()
    except SQLAlchemyError:
        db.rollback();fail(503,'profile_unavailable')
    response.headers['Cache-Control']='no-store';return safe_profile(db.get(Profile,row.user_id))
