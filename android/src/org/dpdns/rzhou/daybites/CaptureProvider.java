package org.dpdns.rzhou.daybites;

import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.UUID;

/** Camera grants use random JPEG slots. The installer gets a read-only APK URI. */
public final class CaptureProvider extends ContentProvider {
    static final String AUTH = "org.dpdns.rzhou.daybites.capture";
    static final Uri UPDATE=Uri.parse("content://"+AUTH+"/update.apk");
    static File directory(Context ctx) { return new File(ctx.getCacheDir(), "camera"); }
    static Uri create(Context ctx) throws IOException {
        File dir = directory(ctx);
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException();
        String name = UUID.randomUUID() + ".jpg";
        if (!new File(dir, name).createNewFile()) throw new IOException();
        return new Uri.Builder().scheme("content").authority(AUTH).appendPath(name).build();
    }
    static File file(Context ctx, Uri u) {
        if(UPDATE.equals(u)) return new File(ctx.getCacheDir(),"update.apk");
        String n = u.getLastPathSegment();
        if (!AUTH.equals(u.getAuthority()) || u.getPathSegments().size()!=1 ||
                n==null || !n.matches("[0-9a-f-]{36}\\.jpg")) throw new SecurityException();
        return new File(directory(ctx), n);
    }
    @Override public boolean onCreate() { return true; }
    @Override public String getType(Uri uri) { return UPDATE.equals(uri) ? "application/vnd.android.package-archive" : "image/jpeg"; }
    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File f=file(getContext(),uri);
        if(UPDATE.equals(uri) && !"r".equals(mode)) throw new SecurityException();
        if(!f.isFile()) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(f,ParcelFileDescriptor.parseMode(mode));
    }
    @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String order) {
        File f=file(getContext(),uri);
        String[] names=projection==null ? new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}:projection;
        MatrixCursor c=new MatrixCursor(names);
        MatrixCursor.RowBuilder r=c.newRow();
        for(String n:names) {
            if(OpenableColumns.DISPLAY_NAME.equals(n)) r.add(f.getName());
            else if(OpenableColumns.SIZE.equals(n)) r.add(f.length());
            else r.add(null);
        }
        return c;
    }
    @Override public Uri insert(Uri uri,ContentValues values){ throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri,String s,String[] args){ throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri,ContentValues values,String s,String[] args){ throw new UnsupportedOperationException(); }
}
