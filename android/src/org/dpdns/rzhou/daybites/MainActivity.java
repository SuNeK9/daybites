package org.dpdns.rzhou.daybites;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.*;
import android.os.*;
import android.provider.MediaStore;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public final class MainActivity extends Activity {
    private static final String HOST="daybites.rzhou.dpdns.org", HOME="https://"+HOST+"/";
    private static final int CAMERA=40, GALLERY=41, MICROPHONE=42;
    private PermissionRequest micRequest;
    private boolean askingMic;
    private void clearMic(){
        PermissionRequest request=micRequest;
        micRequest=null;
        if(request!=null) request.deny();
    }
    private boolean canRecord(PermissionRequest request){
        return !isFinishing() && !isDestroyed() && web!=null && onSite()
            && trusted(request.getOrigin()) && request.getResources().length==1
            && PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(request.getResources()[0]);
    }
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){
        super.onRequestPermissionsResult(code,permissions,results);
        if(code!=MICROPHONE)return;
        askingMic=false;
        PermissionRequest request=micRequest;
        micRequest=null;
        if(request==null)return;
        if(canRecord(request) && results.length==1 && results[0]==android.content.pm.PackageManager.PERMISSION_GRANTED)
            request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
        else request.deny();
    }
    private final AppUpdater updater=new AppUpdater(this,HOME);
    private boolean ime;
    private WebView web;
    private FrameLayout area;
    private final Handler startup=new Handler(Looper.getMainLooper());
    private static final int LOAD_TIMEOUT=12000, MAX_ATTEMPTS=3;
    private int attempt;
    private boolean opened;
    private final Runnable timeout=()->startupFailure("首页加载超时",true);
    private final Runnable retryLoad=()->loadHome();
    private LinearLayout root, cover;
    private TextView message, offline;
    private Button retry;
    private ProgressBar progress;
    private boolean failed, connected=true, watching;
    private String helper;
    private ConnectivityManager network;
    private ValueCallback<Uri[]> pending;
    private Uri capture;
    private boolean multiple;

    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private static boolean trusted(Uri u){
        return u!=null && "https".equals(u.getScheme()) && HOST.equalsIgnoreCase(u.getEncodedAuthority());
    }
    private boolean onSite(){return web.getUrl()!=null && trusted(Uri.parse(web.getUrl()));}
    private void hint(String s){Toast.makeText(this,s,Toast.LENGTH_SHORT).show();}

    @Override protected void onCreate(Bundle saved){
        super.onCreate(saved);
        File[] old=CaptureProvider.directory(this).listFiles();
        if(old!=null) for(File f:old) if(System.currentTimeMillis()-f.lastModified()>3600000L) f.delete();
        try(InputStream in=getAssets().open("companion.js"); ByteArrayOutputStream bytes=new ByteArrayOutputStream()){
            byte[] buf=new byte[4096]; int len;
            while((len=in.read(buf))!=-1) bytes.write(buf,0,len);
            helper=new String(bytes.toByteArray(),StandardCharsets.UTF_8);
        }catch(IOException e){helper="";}
        root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xfffffdf6);
        setContentView(root);
        if(Build.VERSION.SDK_INT>=30){
            getWindow().setDecorFitsSystemWindows(false);
            int light=WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            getWindow().getInsetsController().setSystemBarsAppearance(light,light);
            root.setOnApplyWindowInsetsListener((v,w)->{
                boolean visible=w.isVisible(WindowInsets.Type.ime());
                if(ime && !visible) v.postDelayed(()->{
                    if(!ime && web!=null && onSite()) web.evaluateJavascript(
                        "if(document.activeElement?.matches('textarea[aria-label=记餐输入框]'))document.activeElement.blur()",null);
                },100);
                ime=visible;
                Insets a=w.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(a.left,a.top,a.right,a.bottom);
                return WindowInsets.CONSUMED;
            });
            root.requestApplyInsets();
        }
        offline=label("网络已断开，连接后可继续发送",14);
        offline.setBackgroundColor(0xffffe99a);
        offline.setPadding(dp(8),dp(6),dp(8),dp(6));
        offline.setVisibility(View.GONE);
        root.addView(offline,-1,-2);
        area=new FrameLayout(this);
        root.addView(area,new LinearLayout.LayoutParams(-1,0,1));
        buildCover(area);
        if(Build.VERSION.SDK_INT>=33)
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        network=getSystemService(ConnectivityManager.class);
        connected=network.getActiveNetwork()!=null;
        try{network.registerDefaultNetworkCallback(callback);watching=true;}catch(RuntimeException ignored){}
        openSite();
    }

    private TextView label(String s,int size){
        TextView t=new TextView(this); t.setText(s); t.setGravity(Gravity.CENTER);
        t.setTextSize(size);t.setTextColor(0xff292922);return t;
    }
    private void buildCover(FrameLayout area){
        cover=new LinearLayout(this);
        cover.setBackgroundColor(0xfffffdf6);cover.setGravity(Gravity.CENTER);
        cover.setOrientation(LinearLayout.VERTICAL);cover.setClickable(true);
        ImageView logo=new ImageView(this);logo.setImageResource(R.drawable.brand);
        cover.addView(logo,dp(96),dp(96));
        TextView title=label("食迹  DayBites",24);
        title.setTypeface(Typeface.DEFAULT_BOLD);title.setPadding(0,dp(16),0,dp(10));
        cover.addView(title);
        progress=new ProgressBar(this);cover.addView(progress,dp(28),dp(28));
        message=label("",16);message.setPadding(dp(20),dp(10),dp(20),dp(18));cover.addView(message);
        retry=new Button(this);retry.setText("重新连接");retry.setTextColor(0xff292922);
        GradientDrawable style=new GradientDrawable();style.setColor(0xffffdd59);style.setCornerRadius(dp(16));
        style.setStroke(dp(2),0xff292922);retry.setBackground(style);retry.setOnClickListener(v->openSite());
        cover.addView(retry,dp(160),dp(48));
        area.addView(cover,-1,-1);
    }
    private void createBrowser(){
        clearMic();
        // A cancelled navigation may still deliver onPageFinished. Isolate each attempt.
        if(web!=null){
            WebView old=web;
            web=null;
            area.removeView(old);
            old.stopLoading();
            old.destroy();
        }
        web=new WebView(this);
        area.addView(web,0,new FrameLayout.LayoutParams(-1,-1));

        web.setBackgroundColor(0xfffffdf6);
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString()+" DayBitesAndroid/"+updater.version());
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        web.setWebViewClient(new SiteClient());
        WebView owner=web;
        web.setWebChromeClient(new WebChromeClient(){
            @Override public void onPermissionRequest(PermissionRequest request){
                if(owner!=web || askingMic || !canRecord(request) || !hasWindowFocus()){
                    request.deny();
                    return;
                }
                if(checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)==android.content.pm.PackageManager.PERMISSION_GRANTED){
                    request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                    return;
                }
                micRequest=request;
                askingMic=true;
                requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO},MICROPHONE);
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request){
                if(request==micRequest)micRequest=null;
            }
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> cb,FileChooserParams params){
                if(!onSite() || pending!=null){cb.onReceiveValue(null);return true;}
                pending=cb;
                multiple=params.getMode()==FileChooserParams.MODE_OPEN_MULTIPLE;
                new AlertDialog.Builder(MainActivity.this).setTitle("添加照片")
                    .setItems(new String[]{"拍照", multiple?"从相册选择（最多 3 张）":"从相册选择"},
                        (d,i)->pick(i==0))
                    .setOnCancelListener(d->finishPicker(null)).show();
                return true;
            }
        });
    }
    private void cancelStartup(){
        startup.removeCallbacks(timeout);
        startup.removeCallbacks(retryLoad);
    }
    private void openSite(){
        attempt=0;
        opened=false;
        loadHome();
    }
    private void loadHome(){
        cancelStartup();
        if(isDestroyed()||isFinishing()||opened)return;
        connected=network.getActiveNetwork()!=null;
        if(!connected){
            error("当前没有网络，连接后将自动重试。");
            return;
        }
        attempt++;
        createBrowser();
        failed=false;
        offline.setVisibility(View.GONE);
        cover.setVisibility(View.VISIBLE);
        retry.setVisibility(View.GONE);
        progress.setVisibility(View.VISIBLE);
        message.setText(attempt==1?"正在打开食迹…":"正在重新连接（"+(attempt-1)+"/"+(MAX_ATTEMPTS-1)+"）");
        startup.postDelayed(timeout,LOAD_TIMEOUT);
        web.loadUrl(HOME);
    }
    private void startupFailure(String reason,boolean transientError){
        if(failed||isDestroyed()||isFinishing())return;
        cancelStartup();
        failed=true;
        if(!opened && web!=null)web.stopLoading();
        if(network.getActiveNetwork()==null){
            connected=false;
            error("当前没有网络，连接后将自动重试。");
        }else if(!opened && transientError && attempt<MAX_ATTEMPTS){
            int seconds=attempt==1?1:3;
            error(reason+"，"+seconds+" 秒后自动重试。");
            startup.postDelayed(retryLoad,seconds*1000L);
        }else{
            error(reason+"。请切换 Wi-Fi 或移动数据后重新连接。");
        }
    }
    private void showPage(WebView view,String url){
        if(view!=web||failed||isDestroyed()||url==null||!trusted(Uri.parse(url))||!onSite())return;
        cancelStartup();
        opened=true;
        cover.setVisibility(View.GONE);
        view.evaluateJavascript(helper,null);
        CookieManager.getInstance().flush();
    }
    private void error(String text){
        failed=true;
        offline.setVisibility(View.GONE);
        cover.setVisibility(View.VISIBLE);progress.setVisibility(View.GONE);
        retry.setVisibility(View.VISIBLE);message.setText(text);
    }
    private final class SiteClient extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest req){
            Uri u=req.getUrl();
            if(trusted(u) && "/api/android".equals(u.getPath()) && "1".equals(u.getQueryParameter("check"))){
                if(req.isForMainFrame() && req.hasGesture() && onSite()) updater.check();
                return true;
            }
            if(trusted(u))return false;
            if(req.isForMainFrame() && req.hasGesture() && "https".equals(u.getScheme())){
                try{startActivity(new Intent(Intent.ACTION_VIEW,u));}catch(ActivityNotFoundException e){hint("无法打开链接");}
            }
            return true;
        }
        @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest req){
            Uri uri=req.getUrl();
            if(trusted(uri) && "/api/session".equals(uri.getPath())){
                // Login and logout use fetch, without another page navigation.
                if("GET".equals(req.getMethod())) CookieManager.getInstance().flush();
                else view.postDelayed(()->CookieManager.getInstance().flush(),1200);
            }
            if(trusted(uri) || "blob".equals(uri.getScheme()) || "data".equals(uri.getScheme()))return null;
            return new WebResourceResponse("text/plain","utf-8",403,"Blocked",Collections.emptyMap(),new ByteArrayInputStream(new byte[0]));
        }
        @Override public void onReceivedError(WebView view,WebResourceRequest req,WebResourceError e){
            if(view==web && req.isForMainFrame())
                startupFailure("暂时无法连接食迹",e.getErrorCode()!=ERROR_FAILED_SSL_HANDSHAKE);
        }
        @Override public void onReceivedHttpError(WebView view,WebResourceRequest req,WebResourceResponse res){
            int code=res.getStatusCode();
            if(view==web && req.isForMainFrame())
                startupFailure("食迹服务暂时不可用（"+code+"）",code>=500||code==408);
        }
        @Override public void onPageCommitVisible(WebView view,String url){
            if(view!=web||opened||failed||!trusted(Uri.parse(url)))return;
            // Do not wait for slow images after the login form or app is usable.
            view.evaluateJavascript("!!document.querySelector('input, .lab-nav')",ready->{
                if(!opened && "true".equals(ready))showPage(view,url);
            });
        }
        @Override public void onPageFinished(WebView view,String url){
            showPage(view,url);
        }
        @Override public boolean onRenderProcessGone(WebView view,RenderProcessGoneDetail info){
            if(view!=web)return true;
            if(!failed)cancelStartup();
            area.removeView(view);view.destroy();web=null;
            if(opened)recreate();
            else startupFailure("页面进程已退出",true);
            return true;
        }
    }
    private final ConnectivityManager.NetworkCallback callback=new ConnectivityManager.NetworkCallback(){
        @Override public void onAvailable(Network n){sync();}
        @Override public void onLost(Network n){sync();}
        private void sync(){
            runOnUiThread(()->{
                if(isDestroyed()||isFinishing())return;
                boolean online=network.getActiveNetwork()!=null;
                offline.setVisibility(online||failed?View.GONE:View.VISIBLE);
                // Retry initial navigation only. Never replay a meal or a billed request.
                boolean reconnect=online && !connected && failed;
                connected=online;
                if(reconnect && !opened)openSite();
                else if(!online && !opened && !failed)startupFailure("网络已断开",true);
            });
        }
    };

    private void pick(boolean camera){
        try{
            Intent i;
            if(camera){
                capture=CaptureProvider.create(this);
                i=new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                i.putExtra(MediaStore.EXTRA_OUTPUT,capture);
                i.setClipData(ClipData.newRawUri("photo",capture));
                i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_READ_URI_PERMISSION);
            }else{
                if(Build.VERSION.SDK_INT>=33){
                    i=new Intent(MediaStore.ACTION_PICK_IMAGES).setType("image/*");
                    if(multiple)i.putExtra(MediaStore.EXTRA_PICK_IMAGES_MAX,3);
                }else i=documents();
            }
            startActivityForResult(i,camera?CAMERA:GALLERY);
        }catch(Exception e){
            if(!camera)try{startActivityForResult(documents(),GALLERY);return;}catch(RuntimeException ignored){}
            hint(camera?"相机不可用，请从相册选择":"无法打开相册");finishPicker(null);
        }
    }
    private Intent documents(){
        return new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType("image/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE,multiple);
    }
    private void finishPicker(Uri[] value){
        if(capture!=null){
            revokeUriPermission(capture,Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_READ_URI_PERMISSION);
            if(value==null) CaptureProvider.file(this,capture).delete();
            capture=null;
        }
        ValueCallback<Uri[]> cb=pending;pending=null;
        if(cb!=null)cb.onReceiveValue(value);
    }
    @Override protected void onActivityResult(int req,int status,Intent data){
        super.onActivityResult(req,status,data);
        if(req==AppUpdater.PERMISSION){updater.resumeInstall();return;}
        if(req!=CAMERA && req!=GALLERY)return;
        if(status!=RESULT_OK||pending==null||web==null||!onSite()){finishPicker(null);return;}
        try{
            if(req==CAMERA){
                if(capture!=null&&CaptureProvider.file(this,capture).length()>0){finishPicker(new Uri[]{capture});return;}
            }else if(data!=null){
                ClipData clip=data.getClipData();int n=clip==null?1:clip.getItemCount();
                if(n>(multiple?3:1)){hint("请减少选中的照片数量");finishPicker(null);return;}
                ArrayList<Uri> photos=new ArrayList<>();
                for(int j=0;j<n;j++){
                    Uri u=clip==null?data.getData():clip.getItemAt(j).getUri();
                    if(u==null||!"content".equals(u.getScheme())||CaptureProvider.AUTH.equals(u.getAuthority()))continue;
                    String type=getContentResolver().getType(u);
                    if(type!=null && type.startsWith("image/"))photos.add(u);
                }
                if(!photos.isEmpty()){finishPicker(photos.toArray(new Uri[0]));return;}
            }
        }catch(RuntimeException ignored){}
        hint("照片读取失败，请重新选择");finishPicker(null);
    }
    private void back(){
        if(web==null||failed||!onSite()){moveTaskToBack(true);return;}
        web.evaluateJavascript("(()=>{const d=document.querySelector('dialog[open]');if(d){d.requestClose?d.requestClose():d.close();return true}const a=document.querySelector('.lab-nav a[href=\"#home\"]');if(a&&!a.hasAttribute('aria-current')){a.click();return true}return false})()",
            handled->{if(!"true".equals(handled)&&!isDestroyed())moveTaskToBack(true);});
    }
    @Override public void onBackPressed(){back();}
    @Override protected void onPause(){
        if(!askingMic && web!=null && onSite())
            web.evaluateJavascript("window.dispatchEvent(new Event('daybites-pause'))",null);
        if(!askingMic && web!=null)web.onPause();CookieManager.getInstance().flush();super.onPause();
    }
    @Override protected void onStop(){
        // A system permission sheet pauses the Activity. Actually leaving it stops it.
        clearMic();
        if(web!=null)web.onPause();
        super.onStop();
    }
    @Override protected void onResume(){super.onResume();if(web!=null)web.onResume();}
    @Override protected void onDestroy(){
        clearMic();
        cancelStartup();
        if(watching)network.unregisterNetworkCallback(callback);
        finishPicker(null);
        if(web!=null){((ViewGroup)web.getParent()).removeView(web);web.destroy();web=null;}
        super.onDestroy();
    }
}
