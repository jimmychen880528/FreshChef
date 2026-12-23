export const storageLabels={room_temperature:'常溫',refrigerated:'冷藏',frozen:'冷凍'} as const;
export type Storage=keyof typeof storageLabels;

/** 只擷取無歧義的包裝保存方式，溫度與原始字串留在辨識證據。 */
export function recognizedStorage(raw?:string|null):Storage|null{
  if(!raw)return null;
  const matches=(Object.keys(storageLabels) as Storage[]).filter(mode=>raw.includes(storageLabels[mode]));
  if(matches.length!==1)return null;
  const mode=matches[0];
  const index=raw.indexOf(storageLabels[mode]);
  return /(?:不(?:可|宜|建議|需|須|用)|請勿|勿|禁止)\s*$/.test(raw.slice(0,index))?null:mode;
}
