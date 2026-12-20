import { AlertTriangle } from 'lucide-react';

export function DisclaimerBanner() {
  return (
    <div
      role="alert"
      className="rounded-xl border border-amber-500/40 bg-amber-950/45 px-4 py-3.5 text-amber-100 shadow-lg backdrop-blur-sm"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
        <div className="text-xs leading-relaxed sm:text-sm">
          <span className="mr-1.5 inline-block rounded bg-amber-500/20 px-1.5 py-0.5 text-xs font-bold text-amber-300">
            研究假設與免責聲明
          </span>
          本網頁之分析結果，係建立在一個極端且必然失真的假設之上：『假設基金經理人對未來市場完全沒有任何預設性判斷，單純只依據最新與歷史的價格波動來機械式調整持股。』現實中主動式經理人的操盤高度依賴基本面研究與未來預期，因此本模型結果必然與實務不符，內容僅供量化統計探討與茶餘飯後趣談，不構成任何投資建議或參考價值。
        </div>
      </div>
    </div>
  );
}
