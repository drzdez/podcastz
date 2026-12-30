"""A small client for S3-compatible storage (Amazon S3, Cloudflare R2, Backblaze B2, MinIO, …): list, read, write.

Standard library only, signature version 4, path-style addresses. It never deletes anything.
"""
import datetime
import hashlib
import hmac
import ipaddress
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from . import PodcastzError

EMPTY = hashlib.sha256(b'').hexdigest()
TIMEOUT = 60
RETRIES = 3
HINTS = {
    'InvalidAccessKeyId': 'the storage does not know this access key ID',
    'SignatureDoesNotMatch': 'the secret key does not belong to this access key ID',
    'AccessDenied': 'the key has no rights to this bucket (it needs to list, read and write objects)',
    'NoSuchBucket': 'the bucket does not exist',
    'AuthorizationHeaderMalformed': 'the region is wrong',
    'PermanentRedirect': 'the bucket is in another region',
    'RequestTimeTooSkewed': "the computer's clock is wrong",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a signed request is never repeated to another address
        return None


def check_endpoint(url):
    """The address without a trailing slash; plain http only on the local network."""
    u = urllib.parse.urlsplit((url or '').strip().rstrip('/'))
    if u.scheme not in ('https', 'http') or not u.hostname or u.username or u.password or u.query or u.path:
        raise PodcastzError('The storage address must look like https://s3.example.com, without the bucket')
    if u.scheme == 'http':
        try:
            local = ipaddress.ip_address(u.hostname).is_private
        except ValueError:
            local = u.hostname == 'localhost' or u.hostname.endswith('.local')
        if not local:
            raise PodcastzError('Use https; http is allowed only on the local network')
    return f'{u.scheme}://{u.netloc}'


def sign(method, url, headers, payload_sha, key_id, secret, region, now):
    """The headers with the Authorization of AWS signature version 4 added."""
    u = urllib.parse.urlsplit(url)
    stamp, day = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
    h = {**{k.lower(): v for k, v in headers.items()}, 'host': u.netloc, 'x-amz-date': stamp, 'x-amz-content-sha256': payload_sha}
    names = ';'.join(sorted(h))
    query = '&'.join(sorted(u.query.split('&'))) if u.query else ''
    canonical = '\n'.join([method, u.path or '/', query, *(f'{k}:{h[k]}' for k in sorted(h)), '', names, payload_sha])
    scope = f'{day}/{region}/s3/aws4_request'
    text = '\n'.join(['AWS4-HMAC-SHA256', stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = ('AWS4' + secret).encode()
    for part in (day, region, 's3', 'aws4_request'):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(k, text.encode(), hashlib.sha256).hexdigest()
    return {**h, 'authorization': f'AWS4-HMAC-SHA256 Credential={key_id}/{scope},SignedHeaders={names},Signature={signature}'}


class S3:
    def __init__(self, endpoint, bucket, region, key_id, secret):
        self.endpoint, self.bucket, self.region = check_endpoint(endpoint), bucket, region or 'us-east-1'
        self.key_id, self.secret = key_id, secret
        self.opener = urllib.request.build_opener(NoRedirect)

    def _request(self, method, key='', query=None, path=None, sha=EMPTY, size=0, data=None):
        """An open response. The body is `data`, or the file `path` with the given sha256 and size."""
        q = lambda s: urllib.parse.quote(str(s), safe='-_.~')
        url = f'{self.endpoint}/{q(self.bucket)}' + (f'/{urllib.parse.quote(key, safe="-_.~/")}' if key else '')
        if query:
            url += '?' + '&'.join(f'{q(k)}={q(v)}' for k, v in sorted(query.items()))
        for attempt in range(RETRIES):
            body = open(path, 'rb') if path else data
            try:
                headers = sign(method, url, {}, sha, self.key_id, self.secret, self.region, datetime.datetime.now(datetime.timezone.utc))
                if body is not None:
                    headers.update({'content-length': str(size), 'content-type': 'application/octet-stream'})
                return self.opener.open(urllib.request.Request(url, data=body, headers=headers, method=method), timeout=TIMEOUT)
            except urllib.error.HTTPError as e:
                if e.code == 404 and method == 'GET' and key:
                    return None
                if e.code < 500 and e.code != 429 or attempt == RETRIES - 1:
                    raise PodcastzError(self._explain(e)) from None
            except (urllib.error.URLError, OSError) as e:  # OSError covers timeouts and closed connections
                if attempt == RETRIES - 1:
                    raise PodcastzError(f'The storage {self.endpoint} cannot be reached: {getattr(e, "reason", e)}') from None
            finally:
                if path:
                    body.close()
            time.sleep(1 + attempt * 2)

    def _explain(self, e):
        text = e.read(4000).decode('utf-8', 'replace')
        code = (re.search(r'<Code>([^<]+)</Code>', text) or [None, ''])[1]
        return f'The storage refused the request (HTTP {e.code}{" " + code if code else ""})' + (f': {HINTS[code]}' if code in HINTS else '')

    def list(self, prefix):
        """{key: size} of all objects whose key starts with the prefix."""
        res, token = {}, None
        while True:
            query = {'list-type': 2, 'prefix': prefix, **({'continuation-token': token} if token else {})}
            with self._request('GET', query=query) as r:
                root = ET.fromstring(r.read())
            ns = root.tag[:root.tag.index('}') + 1] if root.tag.startswith('{') else ''
            for c in root.iter(f'{ns}Contents'):
                res[c.findtext(f'{ns}Key')] = int(c.findtext(f'{ns}Size') or 0)
            token = root.findtext(f'{ns}NextContinuationToken')
            if not token:
                return res

    def read(self, key):
        """The content of a small object, or None."""
        r = self._request('GET', key)
        if r is None:
            return None
        with r:
            return r.read()

    def write(self, key, data):
        self._request('PUT', key, data=data, sha=hashlib.sha256(data).hexdigest(), size=len(data)).close()

    def upload(self, key, path, sha, size):
        self._request('PUT', key, path=path, sha=sha, size=size).close()

    def download(self, key, path):
        """False when the object does not exist."""
        r = self._request('GET', key)
        if r is None:
            return False
        with r, open(path, 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        return True
