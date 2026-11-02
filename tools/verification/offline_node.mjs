// Loaded only by the verification runner; the application does not import it.
import net from 'node:net';
import http from 'node:http';
import https from 'node:https';
import tls from 'node:tls';
import {syncBuiltinESMExports} from 'node:module';

function allowed(host,port){
  return ['localhost','127.0.0.1','::1','[::1]'].includes(String(host))&&![8000,8010].includes(Number(port));
}
function guard(value,port){
  let host;
  if(value instanceof URL||typeof value==='string'&&/^https?:/.test(value)){
    const url=new URL(value);host=url.hostname;port=url.port||({"http:":80,"https:":443}[url.protocol]);
  }else if(value&&typeof value==='object'){
    host=value.hostname||value.host||'localhost';port=value.port;
    if(value.path&&!port)throw Error('Verification cannot open IPC sockets.');
  }else{
    host=typeof port==='string'?port:'localhost';port=value;
  }
  if(!allowed(host,port))throw Error('Verification network access is limited to isolated loopback servers.');
}
for(const [object,name] of [[net,'connect'],[net,'createConnection'],[tls,'connect'],[http,'request'],[http,'get'],[https,'request'],[https,'get']]){
  const original=object[name];
  object[name]=function(...args){guard(args[0],args[1]);return original.apply(this,args);};
}
const originalConnect=net.Socket.prototype.connect;
net.Socket.prototype.connect=function(...args){
  const params=Array.isArray(args[0])?args[0]:args;
  guard(params[0],params[1]);return originalConnect.apply(this,args);
};
const originalFetch=globalThis.fetch;
globalThis.fetch=function(input,...args){guard(typeof input==='string'||input instanceof URL?input:input.url);return originalFetch.call(this,input,...args);};
syncBuiltinESMExports();
