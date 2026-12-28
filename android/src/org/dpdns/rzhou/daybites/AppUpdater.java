package org.dpdns.rzhou.daybites;

import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.provider.Settings;
import android.webkit.CookieManager;
import android.widget.Toast;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Arrays;
import org.json.JSONObject;

/** Only user-initiated checks against the fixed site, never a URL from the page or metadata. */
@SuppressWarnings("deprecation")
final class AppUpdater {
    static final int PERMISSION=67;
    private final Activity app;
    private final String home;
    private boolean busy, pending;
    AppUpdater(Activity a,String origin){app=a;home=origin;}
    private PackageInfo installed() throws Exception {
        return app.getPackageManager().getPackageInfo(app.getPackageName(),PackageManager.GET_SIGNATURES);
    }
    String version(){
        try{return installed().versionName;}catch(Exception e){return "";}
    }
    private void hint(String s){Toast.makeText(app,s,Toast.LENGTH_LONG).show();}
    private void fetch(JSONObject meta){
        if(busy || pending)return;
        String cookie=CookieManager.getInstance().getCookie(home);
        if(cookie==null || cookie.isEmpty()){hint("请先登录食迹");return;}
        busy=true;
        hint(meta==null?"正在检查应用更新…":"正在下载并验证安装包…");
        new Thread(()->{
            try {
                if(meta==null){
                    ByteArrayOutputStream data=new ByteArrayOutputStream();
                    read(cookie,"",8192,data);
                    JSONObject info=new JSONObject(data.toString("UTF-8"));
                    boolean newer=info.getInt("versionCode")>installed().versionCode;
                    String name=info.getString("versionName"), notes=info.getString("notes");
                    finish(()->{
                        if(!newer){hint("当前已是最新版 "+version());return;}
                        new AlertDialog.Builder(app).setTitle("发现新版食迹 "+name)
                            .setMessage(notes+"\n\n安装将重启应用，请先确认待记餐次。")
                            .setNegativeButton("稍后",null)
                            .setPositiveButton("下载并安装",(d,i)->fetch(info)).show();
                    });
                } else {
                    download(cookie,meta);
                    finish(this::install);
                }
            }catch(SecurityException e){finish(()->hint("登录已失效，请重新登录食迹"));}
            catch(Exception e){finish(()->hint(meta==null?"检查更新失败，请稍后重试":"下载或校验失败，请重新检查更新"));}
        }).start();
    }
    void check(){fetch(null);}
    private void finish(Runnable action){
        app.runOnUiThread(()->{
            busy=false;
            if(!app.isFinishing() && !app.isDestroyed())action.run();
        });
    }
    private void read(String cookie,String suffix,int limit,OutputStream out)throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL(home+"api/android"+suffix).openConnection();
        try{
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setConnectTimeout(10000);
            c.setReadTimeout(20000);
            c.setRequestProperty("Cookie",cookie);
            int status=c.getResponseCode();
            if(status==401)throw new SecurityException();
            if(status!=200)throw new IOException();
            try(InputStream in=c.getInputStream()){
                byte[] buf=new byte[8192];
                for(int n;(n=in.read(buf))!=-1;){
                    if((limit-=n)<0)throw new IOException();
                    out.write(buf,0,n);
                }
            }
        } finally {c.disconnect();}
    }
    private void download(String cookie,JSONObject info)throws Exception{
        String hash=info.getString("sha256");
        int bytes=info.getInt("bytes");
        if(!hash.matches("[0-9a-f]{64}") || bytes<=0 || bytes>32*1024*1024)throw new IOException();
        File f=File.createTempFile("candidate",".apk",app.getCacheDir());
        try{
            MessageDigest sha=MessageDigest.getInstance("SHA-256");
            try(OutputStream out=new java.security.DigestOutputStream(new FileOutputStream(f),sha)){
                read(cookie,"?download="+hash,bytes,out);
            }
            StringBuilder actual=new StringBuilder();
            for(byte b:sha.digest())actual.append(String.format("%02x",b&255));
            if(f.length()!=bytes || !hash.equals(actual.toString()))throw new IOException();
            PackageInfo self=installed();
            PackageInfo next=app.getPackageManager().getPackageArchiveInfo(f.getPath(),PackageManager.GET_SIGNATURES);
            if(next==null || !self.packageName.equals(next.packageName) || next.versionCode<=self.versionCode
                || next.versionCode!=info.getInt("versionCode") || !info.getString("versionName").equals(next.versionName)
                || self.signatures==null || self.signatures.length==0 || !Arrays.equals(self.signatures,next.signatures))
                throw new IOException();
            if(!f.renameTo(CaptureProvider.file(app,CaptureProvider.UPDATE)))throw new IOException();
        }finally{f.delete();}
    }
    private void install(){
        if(app.getPackageManager().canRequestPackageInstalls()){openInstaller();return;}
        new AlertDialog.Builder(app).setTitle("允许食迹安装更新")
            .setMessage("请在系统设置里允许来自食迹的应用安装，然后返回确认更新。")
            .setNegativeButton("取消",null).setPositiveButton("去设置",(d,i)->{
                try{
                    pending=true;
                    app.startActivityForResult(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:"+app.getPackageName())),PERMISSION);
                }catch(RuntimeException e){pending=false;hint("请在系统设置中允许食迹安装应用后重试");}
            }).show();
    }
    void resumeInstall(){
        if(!pending)return;
        pending=false;
        if(app.getPackageManager().canRequestPackageInstalls())openInstaller();
        else hint("未授权安装，可稍后重新检查更新");
    }
    private void openInstaller(){
        try{
            app.startActivity(new Intent(Intent.ACTION_VIEW)
                .setDataAndType(CaptureProvider.UPDATE,"application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        }catch(RuntimeException e){hint("无法打开系统安装器，请稍后重试");}
    }
}
