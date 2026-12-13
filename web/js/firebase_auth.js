import { FIREBASE_CONFIG } from "./firebase_config.js";

const FIREBASE_APP_CDN = "https://www.gstatic.com/firebasejs/11.6.0/firebase-app.js";
const FIREBASE_AUTH_CDN = "https://www.gstatic.com/firebasejs/11.6.0/firebase-auth.js";

let _authSdk = null;
let _authInstance = null;

async function ensureFirebaseAuth() {
  if (_authInstance && _authSdk) return { auth: _authInstance, sdk: _authSdk };
  const [appMod, authMod] = await Promise.all([
    import(FIREBASE_APP_CDN),
    import(FIREBASE_AUTH_CDN),
  ]);
  const app = appMod.getApps().length ? appMod.getApp() : appMod.initializeApp(FIREBASE_CONFIG);
  _authInstance = authMod.getAuth(app);
  _authSdk = authMod;
  return { auth: _authInstance, sdk: _authSdk };
}

function mapFirebaseError(err) {
  const code = err?.code || "";
  if (code === "auth/popup-closed-by-user") return "已取消 Google 登入視窗";
  if (code === "auth/popup-blocked") return "瀏覽器封鎖了 Google 登入彈窗，請允許彈出視窗後重試";
  if (code === "auth/unauthorized-domain") {
    return "此網域尚未加入 Firebase Console 授權網域（Authentication > Settings > Authorized domains）";
  }
  if (code === "auth/operation-not-allowed") {
    return "尚未在 Firebase Console 啟用 Google 登入供應商";
  }
  return err?.message || "Google 登入失敗";
}

export async function signInWithGooglePopup() {
  try {
    const { auth, sdk } = await ensureFirebaseAuth();
    const provider = new sdk.GoogleAuthProvider();
    provider.setCustomParameters({ prompt: "select_account" });
    const result = await sdk.signInWithPopup(auth, provider);
    return await result.user.getIdToken();
  } catch (err) {
    throw new Error(mapFirebaseError(err));
  }
}

export async function signOutFirebase() {
  if (!_authInstance || !_authSdk) return;
  try {
    await _authSdk.signOut(_authInstance);
  } catch {
    // ignore sign-out errors
  }
}
