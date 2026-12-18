public class Tea {
    string Title() => L.T("메뉴::차");                    // tea
    string Ride()  => L.T("탈것::차");                    // car: same word, other meaning
    string Wait(int s) => L.F("물이 {0}초 뒤에 끓습니다", s);
    string Bad(int n) => $"찻잎 {n}장";                   // can never be a key
    void Log() { Debug.Log("기록은 번역하지 않는다"); }
}
