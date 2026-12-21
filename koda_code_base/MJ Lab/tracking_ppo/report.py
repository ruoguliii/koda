"""Plot only measured validation and held-out data from the current run."""
import sys
from pathlib import Path
import json
root = Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'tracking'/'.mjlab'))
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from metrics import _hit

plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','DejaVu Sans'],
                     'axes.unicode_minus':False,'font.size':10,'axes.titlesize':12,
                     'axes.titleweight':'bold','axes.titlelocation':'left','axes.titlepad':12,
                     'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
                     'axes.edgecolor':'#C6D0DA','axes.labelcolor':'#516479',
                     'text.color':'#162E47','xtick.color':'#52647C','ytick.color':'#52647C',
                     'xtick.major.size':0,'ytick.major.size':0,'legend.frameon':False})
blue,amber,mint,gray = '#2362BF','#C86A10','#087B72','#69788C'
read = lambda name: json.loads((root/name).read_text(encoding='utf-8'))


def layout(title,foot):
    fig,axes = plt.subplots(2,2,figsize=(13.5,8.2))
    fig.subplots_adjust(top=.80,left=.07,bottom=.12,right=.965,hspace=.52,wspace=.24)
    fig.text(.07,.938,title,fontsize=18,weight='bold')
    fig.text(.07,.89,foot,fontsize=10,color=gray)
    for ax in axes.flat:
        ax.set_axisbelow(True)
        ax.grid(axis='y',color='#E5EBF0')
        ax.margins(x=.015)
    return fig,axes.ravel()


def curves():
    rows = [json.loads(x) for x in (root/'history.jsonl').read_text().splitlines()]
    best = read('best.json')['iteration']
    fig,axs = layout('KODA    /    PPO 从零训练记录',
        f'RTX 5080     ·     4,096 并行环境     ·     {rows[-1]["transitions"]/1e6:.1f} M 样本     ·     虚线标出选用的第 {best} 轮     ·     横轴为 PPO 更新轮次')
    def trace(i,key,name,color,style='-'):
        pts = [(r['iteration'],r[key]) for r in rows if key in r]
        if pts:
            axs[i].plot(*zip(*pts),style,lw=2,color=color,label=name)
    trace(0,'train/reward','带探索的训练',blue)
    trace(0,'eval/reward','确定性验证',mint)
    trace(1,'step/steady_error_deg','阶跃后稳态',blue)
    trace(1,'moving/mean_deg','连续运动',amber)
    axs[1].set_yscale('log')
    axs[1].yaxis.set_major_formatter(FuncFormatter(lambda x,_:f'{x:g}'))
    trace(2,'coord/head_share_pct','头部',blue)
    trace(2,'coord/eye_share_pct','眼球',amber)
    trace(3,'command/same_frame_pct','同周期发令',gray,'--')
    trace(3,'physical/eye_first_pct','眼球先动',amber)
    trace(3,'physical/head_first_pct','颈部先动',blue)
    for i,title in enumerate(['每步平均奖励','双眼注视平均误差  /  °，对数轴','有效阶跃的转向占比中位数  /  %','指令与关节运动的时序  /  %']):
        ax=axs[i]
        if i>=2: ax.set_ylim(-3,105)
        ax.axvline(best,color=gray,lw=1,ls=(0,(3,3)))
        ax.set_title(title)
        ax.legend(loc={0:'lower right',1:'upper right'}.get(i,'best'),ncol=2 if i<3 else 1,fontsize=9)
    fig.text(.07,.04,'时序判断采用各组峰速的 10% 及基线噪声门槛。发令分辨率为 20 ms，仿真关节速度分辨率为 1 ms。早期有效样本很少。',fontsize=9,color=gray)
    fig.savefig(root/'training.png',dpi=160)
    plt.close(fig)


def response():
    a = np.load(root/'test.npz')
    d = read('test.json')
    n = len(a['head'])
    hit = a['hit'][:n,:,0]
    g = a['goal'][:n]
    l = a['lenses'][:,49]
    ray = a['rays'][:,49]
    dif = g[:,[49,50]]-l.mean(1)[:,None]
    dif /= np.linalg.norm(dif,axis=2,keepdims=True)
    ok = hit[:,45:50].all(1) & ~_hit(ray,g[:,50,None]-l) & ((dif[:,0]*dif[:,1]).sum(1)<np.cos(np.deg2rad(2)))
    fig,axs = layout('KODA    /    球位突变后 300 ms 内的响应',
        f'独立测试     ·     {ok.sum()} 次有效阶跃     ·     未触发眨眼     ·     横轴为突变后的时间（ms），实线为中位数，色带为四分位区间')
    t = np.arange(300)
    w = np.rad2deg(a['omega'][ok,50:65].reshape(-1,300,7))
    torque = a['motor'][ok,50:65].reshape(-1,300,7)
    for y,c,label in [(np.linalg.norm(w[:,:,:3],axis=2),blue,'颈部'),(np.linalg.norm(w[:,:,3:],axis=2)/np.sqrt(2),amber,'眼球')]:
        lo,mid,hi = np.percentile(y,[25,50,75],axis=0)
        axs[0].fill_between(t,lo,hi,color=c,alpha=.13,lw=0)
        axs[0].plot(t,mid,color=c,label=label,lw=2)
    err = a['err'][:n][ok,50:65].max(2)
    low,median,high = np.percentile(err,[25,50,75],axis=0)
    x = np.arange(20,301,20)
    axs[1].fill_between(x,low,high,color=mint,alpha=.13,lw=0)
    axs[1].plot(x,median,'o-',markersize=3,color=mint,label='误差较大的一眼',lw=2)
    for i,names in enumerate([('Yaw','Roll','Pitch'),('左眼 Yaw','左眼 Pitch','右眼 Yaw','右眼 Pitch')]):
        ax=axs[2+i]
        for j,name in enumerate(names):
            y = np.abs(torque[:,:,j+3*i])
            a1,a2,a3 = np.percentile(y,[25,50,75],axis=0)
            c = (blue,amber,mint,'#8650AD')[j]
            ax.fill_between(t,a1,a3,color=c,alpha=.075,lw=0)
            ax.plot(t,a2,color=c,label=name,lw=1.55,ls='-' if j<2 else '--')
    for ax,title in zip(axs,['关节角速度  /  °/s','双眼注视误差  /  °','颈部输出扭矩绝对值  /  N·m','眼球输出扭矩绝对值  /  N·m']):
        ax.set_title(title)
        ax.set_xlim(0,300)
        ax.set_ylim(bottom=0)
        ax.legend(fontsize=9,loc='upper right',ncol=2)
    fig.text(.07,.04,f'同周期发令 {d["command/same_frame_pct"]:.1f}%     ·     眼球起动领先中位数 {d["physical/eye_lead_ms"]:.1f} ms     ·     双眼重新命中中位数 {d["step/settle_ms"]:.0f} ms（全部成功阶跃）     ·     颈部为三轴合速度，眼球为左右眼合速度的均方根。',fontsize=9,color=gray)
    fig.savefig(root/'response.png',dpi=160)
    plt.close(fig)


if __name__=='__main__':
    curves()
    if (root/'test.json').exists():
        response()
