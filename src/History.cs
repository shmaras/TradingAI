using System;
using System.Text;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Runtime.InteropServices;

// Windows inbox SQLite. Bind all values as UTF-16, encrypted JSON as base64.
public sealed class PortfolioStore : IDisposable {
    const string lib = "winsqlite3.dll";
    [DllImport(lib, CharSet=CharSet.Unicode, ExactSpelling=true, CallingConvention=CallingConvention.Cdecl)]
    static extern int sqlite3_open16(string path, out IntPtr db);
    [DllImport(lib, CharSet=CharSet.Unicode, ExactSpelling=true, CallingConvention=CallingConvention.Cdecl)]
    static extern int sqlite3_prepare16_v2(IntPtr db,string sql,int bytes,out IntPtr stmt,IntPtr tail);
    [DllImport(lib, CharSet=CharSet.Unicode, ExactSpelling=true, CallingConvention=CallingConvention.Cdecl)]
    static extern int sqlite3_bind_text16(IntPtr s,int i,string value,int bytes,IntPtr destructor);
    [DllImport(lib, CallingConvention=CallingConvention.Cdecl)] static extern int sqlite3_step(IntPtr s);
    [DllImport(lib, CallingConvention=CallingConvention.Cdecl)] static extern IntPtr sqlite3_column_text16(IntPtr s,int i);
    [DllImport(lib, CallingConvention=CallingConvention.Cdecl)] static extern int sqlite3_finalize(IntPtr s);
    [DllImport(lib, CallingConvention=CallingConvention.Cdecl)] static extern int sqlite3_close(IntPtr db);
    [DllImport(lib, CallingConvention=CallingConvention.Cdecl)] static extern int sqlite3_busy_timeout(IntPtr db,int ms);
    IntPtr db;
    public PortfolioStore(string path) {
        try {
            Check(sqlite3_open16(path,out db));
            Check(sqlite3_busy_timeout(db,5000));
            Run("CREATE TABLE IF NOT EXISTS samples(utc TEXT PRIMARY KEY, day TEXT NOT NULL, payload TEXT NOT NULL)");
            Run("CREATE INDEX IF NOT EXISTS daily ON samples(day,utc)");
        } catch { Dispose(); throw; }
    }
    static void Check(int rc) { if(rc!=0) throw new InvalidOperationException("SQLite "+rc); }
    string[] Run(string sql,params string[] values) {
        IntPtr s;
        Check(sqlite3_prepare16_v2(db,sql,-1,out s,IntPtr.Zero));
        try {
            for(int i=0;i<values.Length;i++) Check(sqlite3_bind_text16(s,i+1,values[i],-1,new IntPtr(-1)));
            var rows=new List<string>();
            int rc;
            while((rc=sqlite3_step(s))==100) {
                var encoded=Marshal.PtrToStringUni(sqlite3_column_text16(s,0));
                rows.Add(Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(encoded),null,DataProtectionScope.CurrentUser)));
            }
            if(rc!=101) Check(rc);
            return rows.ToArray();
        } finally { sqlite3_finalize(s); }
    }
    public void Save(string utc,string day,string json) {
        var bytes=ProtectedData.Protect(Encoding.UTF8.GetBytes(json),null,DataProtectionScope.CurrentUser);
        Run("INSERT INTO samples VALUES(?,?,?)",utc,day,Convert.ToBase64String(bytes));
    }
    public string[] Latest() { return Run("SELECT payload FROM samples ORDER BY utc DESC LIMIT 1"); }
    public string[] Daily() { return Run("SELECT payload FROM samples WHERE utc IN (SELECT MAX(utc) FROM samples GROUP BY day ORDER BY day DESC LIMIT 32) ORDER BY utc"); }
    public string[] Since(string after) { return Run("SELECT payload FROM samples WHERE utc>? ORDER BY utc LIMIT 500",after); }
    public void Dispose() { if(db!=IntPtr.Zero) { sqlite3_close(db); db=IntPtr.Zero; } }
}
