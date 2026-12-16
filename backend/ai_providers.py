from __future__ import annotations
import json
import os
from urllib.parse import urlparse
import httpx

class AIProviderError(RuntimeError):
    pass


def _approved_custom_url(base_url:str|None)->str:
    if os.getenv('ALLOW_CUSTOM_AI_ENDPOINTS','false').lower() not in {'1','true','yes'}:
        raise AIProviderError('Custom and local AI endpoints are disabled on the public service.')
    if not base_url:
        raise AIProviderError('A custom AI base URL is required.')
    parsed=urlparse(base_url)
    allowed={item.strip().lower() for item in os.getenv('CUSTOM_AI_ALLOWED_HOSTS','').split(',') if item.strip()}
    if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.hostname.lower() not in allowed:
        raise AIProviderError('The custom AI endpoint is not approved by this deployment.')
    return base_url.rstrip('/')

def _extract_openai_responses(data: dict) -> str:
    if data.get('output_text'):
        return data['output_text']
    parts=[]
    for item in data.get('output',[]):
        for c in item.get('content',[]):
            if c.get('type') in {'output_text','text'} and c.get('text'):
                parts.append(c['text'])
    return '\n'.join(parts).strip()

async def complete(provider:str, model:str, api_key:str|None, prompt:str, base_url:str|None=None, max_tokens:int=2200)->str:
    provider=(provider or 'demo').lower().strip()
    timeout=httpx.Timeout(90.0,connect=20.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider=='openai':
            if not api_key: raise AIProviderError('OpenAI API key is required.')
            if not model: raise AIProviderError('Enter an OpenAI model name in AI Settings.')
            r=await client.post('https://api.openai.com/v1/responses',headers={'Authorization':f'Bearer {api_key}','Content-Type':'application/json'},json={'model':model,'input':prompt,'max_output_tokens':max_tokens})
            if r.status_code>=400: raise AIProviderError(f'OpenAI error {r.status_code}: check the model, credentials, or provider limits.')
            return _extract_openai_responses(r.json())
        if provider=='anthropic':
            if not api_key: raise AIProviderError('Anthropic API key is required.')
            if not model: raise AIProviderError('Enter an Anthropic model name in AI Settings.')
            r=await client.post('https://api.anthropic.com/v1/messages',headers={'x-api-key':api_key,'anthropic-version':'2023-06-01','content-type':'application/json'},json={'model':model,'max_tokens':max_tokens,'messages':[{'role':'user','content':prompt}]})
            if r.status_code>=400: raise AIProviderError(f'Anthropic error {r.status_code}: check the model, credentials, or provider limits.')
            return '\n'.join(x.get('text','') for x in r.json().get('content',[]) if x.get('type')=='text').strip()
        if provider=='gemini':
            if not api_key: raise AIProviderError('Google Gemini API key is required.')
            if not model: raise AIProviderError('Enter a Gemini model name in AI Settings.')
            url=f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
            r=await client.post(url,headers={'x-goog-api-key':api_key},json={'contents':[{'parts':[{'text':prompt}]}],'generationConfig':{'maxOutputTokens':max_tokens}})
            if r.status_code>=400: raise AIProviderError(f'Gemini error {r.status_code}: check the model, credentials, or provider limits.')
            parts=[]
            for c in r.json().get('candidates',[]):
                for p in c.get('content',{}).get('parts',[]):
                    if p.get('text'): parts.append(p['text'])
            return '\n'.join(parts).strip()
        if provider=='openrouter':
            if not api_key: raise AIProviderError('OpenRouter API key is required.')
            if not model: raise AIProviderError('Enter an OpenRouter model name in AI Settings.')
            r=await client.post('https://openrouter.ai/api/v1/chat/completions',headers={'Authorization':f'Bearer {api_key}','Content-Type':'application/json'},json={'model':model,'messages':[{'role':'user','content':prompt}],'max_tokens':max_tokens})
            if r.status_code>=400: raise AIProviderError(f'OpenRouter error {r.status_code}: check the model, credentials, or provider limits.')
            return r.json()['choices'][0]['message']['content'].strip()
        if provider=='ollama':
            url=_approved_custom_url(base_url)+'/api/generate'
            if not model: raise AIProviderError('Enter the installed Ollama model name.')
            r=await client.post(url,json={'model':model,'prompt':prompt,'stream':False})
            if r.status_code>=400: raise AIProviderError(f'Ollama error {r.status_code}: check the model, credentials, or provider limits.')
            return r.json().get('response','').strip()
        if provider=='custom':
            base_url=_approved_custom_url(base_url)
            if not model: raise AIProviderError('Enter a model name.')
            headers={'Content-Type':'application/json'}
            if api_key: headers['Authorization']=f'Bearer {api_key}'
            url=base_url
            if not url.endswith('/chat/completions'): url+='/chat/completions'
            r=await client.post(url,headers=headers,json={'model':model,'messages':[{'role':'user','content':prompt}],'max_tokens':max_tokens})
            if r.status_code>=400: raise AIProviderError(f'Custom provider error {r.status_code}: check the model, credentials, or provider limits.')
            return r.json()['choices'][0]['message']['content'].strip()
        raise AIProviderError(f'Unsupported provider: {provider}')
