<template>
  <div class="app">
    <div class="sidebar">
      <div class="sb-icon on">🏠</div><div class="sb-icon">📄</div><div class="sb-icon">✉️</div>
      <div class="sb-icon">📁</div><div class="sb-icon">☰</div><div class="sb-spacer"/>
      <div class="sb-icon">👤</div><div class="sb-icon" @click="showSettings=true">⚙️</div><div class="sb-icon">?</div>
    </div>

    <div class="main">
      <div class="topbar">
        <div class="modes"><span class="m" :class="{on:workMode==='manual'}" @click="workMode='manual'">👋 手动</span><span class="m" :class="{on:workMode==='auto'}" @click="workMode='auto'">♻️ 自动</span><span class="m" :class="{on:workMode==='script'}" @click="workMode='script'">📄 剧本</span></div>
        <a-button size="small" type="text" @click="saveDraft" style="color:#aaa;font-size:10px;margin-left:8px">💾 保存草稿</a-button>
        <a-button size="small" type="text" @click="showHelp" style="color:#666;font-size:10px;margin-left:4px">?</a-button>
        <span class="wbtn" @click="minimize">─</span><span class="wbtn" @click="maximize">☐</span><span class="wbtn" @click="close">✕</span>
      </div>

      <a-row :gutter="[10,10]" class="content">
        <!-- 左列 -->
        <a-col :span="8">
          <div class="card">
            <div class="hd"><b class="n">1</b>提取文案<b class="q">?</b></div>
            <div class="bd">
              <div class="lb">视频链接</div>
              <div class="r"><a-input v-model:value="parseUrl" placeholder="粘贴链接或上传视频文件" size="small"/><a-button type="primary" size="small" :loading="parsing" @click="doParse">提取文案</a-button><a-button size="small" @click="uploadVideoForASR">📁 上传视频</a-button><a-button size="small" @click="syncCookies">🔄 Cookie</a-button></div>
              <div class="lb">原文案</div>
              <a-textarea v-model:value="scriptText" :rows="9" placeholder="提取的文案将显示在这里..."/>
              <div class="r" style="margin-top:4px"><a-button size="small" @click="pasteClipboard">粘贴</a-button><a-button size="small" @click="copyScript">复制</a-button><a-button size="small" @click="scriptText=''">清空</a-button><span class="cnt" style="margin-left:auto">{{ scriptText.length }}字</span></div>
            </div>
          </div>
          <div class="card">
            <div class="hd"><b class="n">2</b>改写文案<b class="q">?</b></div>
            <div class="bd">
              <div class="r"><a-select size="small" style="flex:1" defaultValue="通用口播脚本"><a-select-option value="通用口播脚本">通用口播脚本</a-select-option></a-select><a-select size="small" style="width:70px" defaultValue="自定义"><a-select-option value="自定义">自定义</a-select-option></a-select><a-input size="small" style="width:46px" defaultValue="200"/><span class="dim">字</span></div>
              <div class="r" style="margin-top:6px;flex-wrap:wrap"><a-button type="primary" size="small" :loading="aiWriting" @click="aiWrite">✍️ 一键改写文案</a-button><a-button size="small" class="bo" @click="aiTitle">🤖 AI生成标题</a-button><a-button size="small" class="bg" :loading="legalChecking" @click="legalCheck">⚖️ 法务审查</a-button><a-button size="small" @click="undoRewrite" :disabled="!prevScript">↩ 撤销</a-button><a-button size="small" @click="showCompare=!showCompare" :disabled="!prevScript">📋 对比</a-button></div>
              <div v-if="legalResult" class="legal" :class="legalResult.risk"><b>{{ legalResult.risk==='pass'?'✅ 通过':legalResult.risk==='warn'?'⚠️ 注意':'🚫 风险' }}</b> {{ legalResult.advice }}</div>
              <div class="lb" style="margin-top:8px">改写内容</div>
              <a-textarea :rows="5" placeholder="改写的文案将显示在这里..." :value="scriptText"/>
              <div v-if="showCompare && prevScript" class="diff-box">
                <div class="lb">原文案</div>
                <div class="diff-old">{{ prevScript }}</div>
              </div>
              <div class="cnt">{{ scriptText.length }}字</div>
            </div>
          </div>
        </a-col>

        <!-- 中列 -->
        <a-col :span="8">
          <div class="card">
            <div class="hd"><b class="n">3</b>声音设置<b class="q">?</b><span class="tip" @click="pickAudio">上传声音</span></div>
            <div class="bd">
              <div v-if="ttsAudio" class="ok">🔊 声音渲染成功 · 在线</div>
              <div class="lb">选择声音</div>
              <div class="r"><a-select v-model:value="voiceId" size="small" style="flex:1"><a-select-option value="moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1">宝哥（克隆音色）</a-select-option><a-select-option value="male-qn-qingse">青涩青年音</a-select-option><a-select-option value="female-shaonv">少女音</a-select-option><a-select-option value="female-yujie">御姐音</a-select-option></a-select><a-button size="small" shape="circle" @click="refreshVoices">↻</a-button></div>
              <div class="r" style="margin-top:6px"><span class="dim" style="width:26px">语速</span><a-select v-model:value="speedLabel" size="small" style="width:56px"><a-select-option value="正常">正常</a-select-option></a-select><a-slider v-model:value="ttsSpeed" :min="0.5" :max="2" :step="0.1" style="flex:1;margin:0 6px"/><span class="dim" style="width:18px">{{ttsSpeed}}</span></div>
              <div class="r" style="margin-top:6px"><span class="dim" style="width:26px">情绪</span><a-select size="small" style="width:56px" defaultValue="正常"><a-select-option value="正常">正常</a-select-option></a-select><a-slider :default-value="0.3" :min="0" :max="1" :step="0.1" style="flex:1;margin:0 6px"/><span class="dim" style="width:18px">0.3</span></div>
              <a-button type="primary" block size="small" :loading="ttsRunning" @click="doTTS" style="margin-top:6px">🎧 试听声音</a-button>
              <div class="lb" style="margin-top:8px">克隆进度</div>
              <div class="drop"><span v-if="!ttsAudio">🔊<br>克隆的声音将在这里播放<br>拖拽或点击可上传或替换音频</span><audio v-else :src="'file://'+ttsAudio" controls style="width:100%;height:22px"/></div>
            </div>
          </div>
          <div class="card">
            <div class="hd"><b class="n">4</b>数字人生成<b class="q">?</b><span class="tip" @click="dhPickImage">上传形象</span></div>
            <div class="bd">
              <div class="lb">选择数字人形象 · 驱动背景</div>
              <div class="r"><a-select size="small" style="flex:1" defaultValue="直播女声"><a-select-option value="">选择形象</a-select-option></a-select><a-select size="small" style="flex:1" defaultValue="自动恢复"><a-select-option value="">驱动背景</a-select-option></a-select></div>
              <div v-if="dhImage" class="ok" style="margin-top:4px">📷 {{ dhImage.name }}</div>
              <div class="lb" style="margin-top:6px">数字人驱动版本</div>
              <a-select size="small" style="width:100%" defaultValue="高清基础版v2"><a-select-option value="aliyun720">阿里云万相 720P</a-select-option><a-select-option value="aliyun480">阿里云万相 480P</a-select-option><a-select-option value="sadtalker">SadTalker 本地</a-select-option></a-select>
              <a-button type="primary" block size="small" :loading="dhRunning" @click="doDigitalHuman" style="margin-top:6px">👤 生成视频</a-button>
              <div class="lb" style="margin-top:8px">数字人预览</div>
              <div class="drop"><span v-if="!outputVideo">👤<br>暂无预览画面<br>生成后视频将在此处显示</span><video v-else :src="'file://'+outputVideo" controls style="width:100%;max-height:150px;border-radius:4px"/></div>
            </div>
          </div>
        </a-col>

        <!-- 右列 -->
        <a-col :span="8">
          <div class="card tall">
            <div class="hd"><b class="n">5</b>视频剪辑<b class="q">?</b></div>
            <div class="bd clip">
              <div class="cl">
                <div class="lb">视频源</div>
                <div class="r"><a-input size="small" placeholder="自动识别上一步提取人脸频，若手动选择" style="flex:1"/><a-button size="small" @click="pickVideoFile">📁</a-button></div>
                <div class="lb" style="margin-top:8px">字幕设置（关闭字幕后才可以配音解说）</div>
                <div class="r" style="gap:10px;font-size:10px;color:#aaa"><a-switch v-model:checked="subEnable" size="small"/>启用<a-radio :checked="true">字幕过滤</a-radio><a-radio :checked="false">仅打字幕</a-radio></div>
                <div class="lb" style="margin-top:8px">混剪（选中后）素材 · 视频背景</div>
                <a-select size="small" style="width:100%" defaultValue="不混剪"><a-select-option value="">不混剪</a-select-option></a-select>
                <div class="r" style="margin-top:6px"><a-button size="small">视频背景模糊</a-button><span style="margin:0 4px">🔊</span><a-slider :default-value="8" :min="0" :max="100" style="flex:1"/><span class="dim" style="width:30px">8.0%</span></div>
                <div class="r" style="margin-top:4px"><span class="dim" style="width:50px">人声音量</span><a-slider :default-value="1" :min="0" :max="2" :step="0.1" style="flex:1"/><span class="dim" style="width:18px">1</span></div>
                <div class="r" style="margin-top:4px"><span class="dim" style="width:50px">BGM音量</span><a-slider :default-value="0.3" :min="0" :max="1" :step="0.1" style="flex:1"/><span class="dim" style="width:18px">0.3</span></div>
                <div class="lb" style="margin-top:8px">剪辑口（自动识别静音片段）</div>
                <a-switch v-model:checked="clipMute" size="small"/> 启用剪辑口
                <div class="r" style="margin-top:8px;gap:6px"><a-button size="small" @click="autoSub">✍️ 编辑字幕</a-button><a-button type="primary" size="small" :loading="composing" :disabled="!ttsAudio" @click="doCompose">👁 预览视频</a-button></div>
              </div>
              <div class="cr">
                <div class="lb">视频预览</div>
                <div class="drop" style="flex:1"><span v-if="!outputVideo">📷<br>预览视频画面<br>生成后视频将在此处播放</span><video v-else :src="'file://'+outputVideo" controls style="width:100%;max-height:220px;border-radius:4px"/></div>
              </div>
            </div>
          </div>
          <a-row :gutter="[8,0]" style="height:160px">
            <a-col :span="12">
              <div class="card small">
                <div class="hd"><b class="n">6</b>视频导出（用于发布）<b class="q">?</b></div>
                <div class="bd">
                  <div class="lb">标题</div>
                  <div class="r"><a-input v-model:value="titleH1" size="small" placeholder="输入视频标题" style="flex:1"/><a-button size="small" @click="aiTitle">一键生成</a-button></div>
                  <div class="lb" style="margin-top:6px">视频封面</div>
                  <div class="r" style="gap:4px;flex-wrap:wrap"><a-button size="small" @click="captureCover">📷</a-button><a-select size="small" style="width:120px" defaultValue="默认截图(第5秒)"><a-select-option value="">默认截图</a-select-option></a-select><a-button size="small" @click="pickCover">更换封面</a-button><a-button size="small" @click="openVideo">打开预览</a-button></div>
                  <div class="lb" style="margin-top:6px">分辨率</div>
                  <a-select v-model:value="exportRes" size="small" style="width:100%"><a-select-option value="720P">720P</a-select-option><a-select-option value="1080P">1080P</a-select-option><a-select-option value="4K">4K</a-select-option></a-select>
                  <div class="lb" style="margin-top:6px">描述</div>
                  <a-textarea :rows="1" placeholder="输入视频描述..."/><div class="cnt">0 / 100</div>
                </div>
              </div>
            </a-col>
            <a-col :span="12">
              <div class="card small">
                <div class="hd"><b class="n">7</b>视频发布<b class="q">?</b></div>
                <div class="bd">
                  <div class="lb">视频地址 · 投稿简称</div>
                  <div class="r"><a-input size="small" placeholder="自动发布:上一步视频..." style="flex:1"/><a-button size="small" @click="refreshVideoPath">刷新地址</a-button></div>
                  <div class="lb" style="margin-top:6px">发布平台</div>
                  <div class="r" style="flex-wrap:wrap"><a-checkbox v-model:checked="pubDY">抖音</a-checkbox><a-checkbox v-model:checked="pubKS">快手</a-checkbox><a-checkbox v-model:checked="pubXHS">小红书</a-checkbox></div>
                  <div class="lb" style="margin-top:6px">发布方式</div>
                  <div style="font-size:10px;color:#aaa"><a-checkbox v-model:checked="pubNow">直接发布</a-checkbox><a-checkbox v-model:checked="pubSched">定时</a-checkbox></div>
                  <a-date-picker v-if="pubSched" v-model:value="pubTime" show-time size="small" style="width:100%;margin-top:4px" placeholder="选择发布时间"/>
                  <a-button type="primary" block size="small" style="margin-top:6px" @click="doPublish">↑ 立即发布</a-button>
                </div>
              </div>
            </a-col>
          </a-row>
        </a-col>
      </a-row>
    </div>
    <SettingsModal v-if="showSettings" @close="showSettings=false"/>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import SettingsModal from '@/components/SettingsModal.vue'

const showSettings=ref(false)
const parseUrl=ref(''),parsing=ref(false),scriptText=ref('')
const aiWriting=ref(false),prevScript=ref(''),showCompare=ref(false),legalChecking=ref(false),legalResult=ref(null)
const voiceId=ref('moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1'),speedLabel=ref('正常'),ttsSpeed=ref(1.3),ttsRunning=ref(false),ttsAudio=ref(''),ttsDuration=ref(0)
const subEnable=ref(true),dhRunning=ref(false),outputVideo=ref('')
const titleH1=ref(''),composing=ref(false),subtitles=ref([])
const pubDY=ref(true),pubKS=ref(false),pubXHS=ref(false),pubNow=ref(false),pubSched=ref(true),pubTime=ref(null)
const exportRes=ref('720P'),fullPreview=ref(false)
const dhImage=ref(null),workMode=ref('manual'),clipMute=ref(false)

onMounted(async()=>{try{const s=await window.api.python.getStatus()}catch{}})

async function doParse(){if(!parseUrl.value)return;parsing.value=true
// 用 Electron net（绕过 CORS）直接调 copypilot
const r=await window.api.videoParser.parse(parseUrl.value)
parsing.value=false
if(r.success){
  scriptText.value=r.data?.extracted_text||r.data?.description||''
  message.success(`提取完成 ${scriptText.value.length}字`)
} else {message.error(r.error||'提取失败')}
}
async function aiWrite(){if(!scriptText.value){message.warn('先输入文案');return};prevScript.value=scriptText.value;aiWriting.value=true;const r=await window.api.python.call('llmModule','sendMessage',{prompt:`改写以下文案，更口语化有感染力，150字：\n${scriptText.value}`});aiWriting.value=false;if(r.success)scriptText.value=r.data}
function undoRewrite(){if(prevScript.value){scriptText.value=prevScript.value;prevScript.value='';showCompare.value=false;message.success('已撤销')}}
async function aiTitle(){if(!scriptText.value)return;const r=await window.api.python.call('llmModule','sendMessage',{prompt:`生成视频标题8字内：\n${scriptText.value.slice(0,200)}`});if(r.success)titleH1.value=r.data}
async function legalCheck(){if(!scriptText.value)return;legalChecking.value=true;legalResult.value=null;const r=await window.api.python.call('llmModule','sendMessage',{prompt:`法务审查：\n${scriptText.value}\n返回JSON:{"risk":"pass/warn/block","advice":"建议"}`});legalChecking.value=false;if(r.success){try{const j=JSON.parse((r.data.match(/\{[\s\S]*\}/)||['{}'])[0]);legalResult.value=j}catch{legalResult.value={risk:'pass',advice:r.data}}}}
async function doTTS(){if(!scriptText.value){message.warn('先输入文案');return};ttsRunning.value=true;const d=await window.api.file.getTempDir();const o=await window.api.path.join(d,`t_${Date.now()}.mp3`);const r=await window.api.python.call('voiceCloneModule','soundClone',{text:scriptText.value,voice_id:voiceId.value,output_path:o,speed:ttsSpeed.value,model:'speech-02-turbo'});ttsRunning.value=false;if(r.success){ttsAudio.value=r.data.output_path;ttsDuration.value=Math.round(r.data.duration)}else message.error(r.error)}
function autoSub(){if(!scriptText.value)return;const s=scriptText.value.replace(/\n/g,' ').split(/[，。！？,\.!\?]/).filter(s=>s.trim());const d=ttsDuration.value||s.length*2;const c=scriptText.value.length/d;let t=0;subtitles.value=s.map(x=>{const e=x.length/c;const r={start:+t.toFixed(1),end:+(t+e).toFixed(1),text:x.trim()};t+=e;return r});message.success(`拆分${subtitles.value.length}条`)}
async function doCompose(){if(!ttsAudio.value){message.warn('先生成配音');return};composing.value=true;if(subtitles.value.length===0)autoSub();const d=await window.api.file.getTempDir();const o=await window.api.path.join(d,`f_${Date.now()}.mp4`);const r=await window.api.python.call('videoComposeModule','compose',{config:{audioFile:ttsAudio.value,titleH1:titleH1.value||'宝哥智能体',subtitles:subtitles.value,outputFile:o}});composing.value=false;if(r.success){outputVideo.value=r.data.outputFile;message.success('完成')}}
async function doDigitalHuman(){if(!ttsAudio.value)return;dhRunning.value=true;const d=await window.api.file.getTempDir();const r=await window.api.python.call('humanModule','generateDigitalHuman',{audio_file:ttsAudio.value,video_file:dhImage.value?.path||'',output_dir:d,model_version:'aliyun720'});dhRunning.value=false;if(r.success){outputVideo.value=r.data.output_file;message.success('数字人完成')}}

function pasteClipboard(){navigator.clipboard.readText().then(t=>{if(t)scriptText.value=t})}
async function uploadVideoForASR(){
  const i=document.createElement('input');i.type='file';i.accept='video/*,audio/*'
  i.onchange=async e=>{
    const f=e.target.files[0];if(!f)return
    message.loading('提取音频并转文字...',0)
    try{
      const r=await window.api.python.call('videoParserModule','transcribe_file',{file_path:f.path})
      message.destroy()
      if(r.success && r.data.extracted_text){
        scriptText.value=r.data.extracted_text
        message.success(`提取完成 ${r.data.extracted_text.length}字`)
      }else{message.error(r.error||'转写失败')}
    }catch(e){message.destroy();message.error(e.message)}
  };i.click()
}
async function syncCookies(){try{const r=await fetch('http://localhost:8899/api/sync-cookies');const d=await r.json();message[d.ok?'success':'error'](d.ok?'Cookie已同步，现在可以提取了':'同步失败，请先在Chrome登录douyin.com')}catch(e){message.error('逐字稿服务未启动')}}
function copyScript(){navigator.clipboard.writeText(scriptText.value).then(()=>message.success('已复制'))}
async function saveDraft(){if(!scriptText.value){message.warn('无内容可保存');return};await window.api.db.create('draft',{id:'draft_'+Date.now(),title:titleH1.value||'未命名',template_id:'manual',content:JSON.stringify({text:scriptText.value,title:titleH1.value,voice:voiceId.value,speed:ttsSpeed.value})});message.success('草稿已保存')}
function dhPickImage(){const i=document.createElement('input');i.type='file';i.accept='image/*,video/*';i.onchange=e=>{const f=e.target.files[0];if(f)dhImage.value={name:f.name,path:f.path}};i.click()}
function pickAudio(){const i=document.createElement('input');i.type='file';i.accept='audio/*';i.onchange=e=>{const f=e.target.files[0];if(f)message.info('已选择: '+f.name)};i.click()}
function pickVideoFile(){const i=document.createElement('input');i.type='file';i.accept='video/*';i.onchange=e=>{const f=e.target.files[0];if(f)message.info('已选择: '+f.name)};i.click()}
function pickCover(){const i=document.createElement('input');i.type='file';i.accept='image/*';i.onchange=e=>{const f=e.target.files[0];if(f)message.info('封面已选择: '+f.name)};i.click()}
function captureCover(){if(outputVideo.value){message.info('从视频截图...')}else{message.warn('先生成视频')}}
function refreshVoices(){message.info('声音列表已刷新')}
function refreshVideoPath(){if(outputVideo.value){message.success('地址已更新')}else{message.warn('先生成视频')}}
function doPublish(){const plats=[];if(pubDY.value)plats.push('抖音');if(pubKS.value)plats.push('快手');if(pubXHS.value)plats.push('小红书');if(!plats.length){message.warn('选择发布平台');return};if(pubSched.value && !pubTime.value){message.warn('选择定时时间');return};message.success(`发布到: ${plats.join('、')} ${pubSched.value?'(定时)':''}`)}
function showHelp(){message.info('宝哥智能体 · 7步工作台\n1提取→2改写→3配音→4数字人→5剪辑→6导出→7发布')}
function toggleFullPreview(){fullPreview.value=!fullPreview.value}
function minimize(){window.api?.window?.minimize()} function maximize(){window.api?.window?.maximize()} function close(){window.api?.window?.close()}
</script>

<style scoped>
.app{height:100vh;display:flex;background:#161724;color:#fff;font-size:12px}
.sidebar{width:44px;min-width:44px;background:#13131c;display:flex;flex-direction:column;align-items:center;padding:10px 0;gap:6px;border-right:1px solid rgba(255,255,255,0.04)}
.sb-icon{width:32px;height:32px;display:flex;align-items:center;justify-content:center;border-radius:6px;font-size:14px;color:#6e7285;cursor:pointer}
.sb-icon.on{background:linear-gradient(135deg,#5357ff,#af54ff);color:#fff}
.sb-icon:hover{color:#fff;background:rgba(255,255,255,0.04)} .sb-spacer{flex:1}
.main{flex:1;display:flex;flex-direction:column;overflow:hidden}
.topbar{display:flex;align-items:center;gap:6px;padding:4px 12px;background:#1a1a28;border-bottom:1px solid rgba(255,255,255,0.04)}
.modes{display:flex;gap:4px}.m{padding:3px 14px;border-radius:5px;font-size:11px;cursor:pointer;color:#6e7285;background:rgba(255,255,255,0.03)}.m.on{background:linear-gradient(135deg,#5357ff,#af54ff);color:#fff}
.qh{width:20px;height:20px;border-radius:50%;border:1px solid #444;display:flex;align-items:center;justify-content:center;font-size:10px;color:#666;cursor:help;margin-left:auto}
.wbtn{color:#555;cursor:pointer;padding:1px 5px;font-size:11px}.wbtn:hover{color:#aaa}
.content{padding:8px !important;flex:1;overflow-y:auto;margin:0 !important}

.card{background:#1e1f31;border:1px solid rgba(255,255,255,0.04);border-radius:8px;display:flex;flex-direction:column;overflow:hidden;margin-bottom:10px}
.card.tall{flex:1;margin-bottom:0}
.card.small{height:100%;margin-bottom:0}
.hd{padding:8px 10px;font-size:12px;font-weight:600;color:#ddd;border-bottom:1px solid rgba(255,255,255,0.04);display:flex;align-items:center;gap:4px}
.bd{padding:8px 10px;flex:1;overflow-y:auto}
.n{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:4px;background:linear-gradient(135deg,#5357ff,#af54ff);color:#fff;font-size:10px;font-weight:700;margin-right:2px}
.q{width:16px;height:16px;border-radius:50%;border:1px solid #555;color:#555;font-size:9px;display:inline-flex;align-items:center;justify-content:center;cursor:help;margin-left:auto}
.tip{font-size:10px;color:#af54ff;font-weight:400;cursor:pointer}
.lb{font-size:10px;color:#6e7285;margin-bottom:3px}
.r{display:flex;gap:4px;align-items:center}
.ok{font-size:10px;color:#25a868;background:rgba(37,168,104,0.1);padding:3px 8px;border-radius:3px;margin-bottom:4px}
.drop{margin-top:4px;padding:12px;border:1px dashed rgba(255,255,255,0.06);border-radius:6px;text-align:center;color:#555;font-size:10px;min-height:48px;display:flex;align-items:center;justify-content:center}
.cnt{text-align:right;font-size:10px;color:#555}.dim{font-size:10px;color:#888}
.legal{margin-top:6px;padding:6px 8px;border-radius:4px;font-size:10px;line-height:1.5}
.legal.pass{background:rgba(37,168,104,0.1);color:#25a868}.legal.warn{background:rgba(255,143,44,0.1);color:#ff8f2c}.legal.block{background:rgba(255,71,87,0.1);color:#ff4757}
.clip{display:flex;gap:12px;flex:1}.cl{flex:1.2}.cr{flex:1;display:flex;flex-direction:column;border-left:1px solid rgba(255,255,255,0.04);padding-left:12px}
.bo{background:#ff8f2c!important;border-color:#ff8f2c!important;color:#fff!important}
.bg{background:#25a868!important;border-color:#25a868!important;color:#fff!important}
.diff-box{margin-top:8px;padding:8px;background:rgba(255,143,44,0.06);border-radius:4px;max-height:120px;overflow-y:auto}
.diff-old{font-size:10px;color:#888;white-space:pre-wrap;margin-top:2px}
.full-preview{z-index:999;position:fixed;inset:0;background:rgba(0,0,0,0.9);display:flex;align-items:center;justify-content:center}
.full-preview video{max-width:90vw;max-height:90vh}

::-webkit-scrollbar{width:4px}::-webkit-scrollbar-thumb{background:rgba(255,255,255,0.06);border-radius:2px}
:deep(.ant-btn-primary){background:linear-gradient(135deg,#5357ff,#af54ff)!important;border:none!important;border-radius:5px!important;font-size:11px!important}
:deep(.ant-input),:deep(.ant-select-selector),:deep(.ant-input-affix-wrapper){background:rgba(255,255,255,0.03)!important;border-color:rgba(255,255,255,0.06)!important;color:#ddd!important;font-size:11px!important;border-radius:4px!important}
:deep(.ant-input::placeholder){color:#555!important}
:deep(textarea.ant-input){background:rgba(0,0,0,0.2)!important;border-color:rgba(255,255,255,0.04)!important}
:deep(.ant-slider-track){background:linear-gradient(135deg,#5357ff,#af54ff)!important}
:deep(.ant-slider-handle){border-color:#af54ff!important}
:deep(.ant-switch-checked){background:#5357ff!important}
:deep(.ant-row){height:100%}
</style>
