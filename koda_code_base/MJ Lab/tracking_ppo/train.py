"""KODA independent MJLab PPO experiment. Run with koda python -s -B train.py."""
import argparse
from copy import deepcopy
from dataclasses import asdict
import json
import os
from pathlib import Path
import time
from simulation import Plant
import torch
import numpy as np
from tensordict import TensorDict
from mjlab.rl import (MjlabOnPolicyRunner, RslRlOnPolicyRunnerCfg,
                      RslRlModelCfg, RslRlPpoAlgorithmCfg)
import dynamics as dyn
from targets import paths, T, MIX
from task import HERE, DT, DEG, LIMITS
from validation import Probe


class TrackingEnv:
    cfg = dict(episode_steps=T, action_frequency=50, physics_frequency=1000)
    num_actions, max_episode_length = 7,T
    def __init__(self,n):
        self.sim = Plant(n)
        self.num_envs,self.device = n,self.sim.device
        self.done = torch.ones(n,device=self.device,dtype=torch.bool)
        self.ongoing = ~self.done
        self.stats = []
        self.reset()

    def reset(self):
        self.sim.reset_all()
        self.goal,self.blink,_ = paths(self.num_envs,self.device)
        self.i = 0

    def get_observations(self):
        i = self.i
        x = self.sim.observe(self.goal[i],self.goal[max(i-1,0)],self.blink[i])
        return TensorDict({"policy":x},batch_size=[self.num_envs])

    def step(self, actions):
        s,i = self.sim,self.i
        s.advance(actions,self.blink[i])
        lens, basis,_ = s.pose()
        r, theta, hit, risk, penalty = s.task.score(s.q,self.goal[i],self.blink[i],lens,basis)
        self.stats.append(torch.stack((r.mean(),theta.mean(),100*hit.float().mean(),
                          100*risk.float().mean(),penalty.mean(),self.blink[i].mean())))
        self.i += 1
        done = self.ongoing
        if self.i==T:
            self.reset()
            done = self.done
        return self.get_observations(),r,done,{"time_outs":done}


def save(obj,path):
    tmp = path.with_suffix('.tmp')
    torch.save(obj,tmp)
    tmp.replace(path)


def train(args):
    os.environ['NO_PROXY'] = ','.join(filter(None,[os.getenv('NO_PROXY'),'.coreweave.com','.wandb.ai','api.wandb.ai','localhost','127.0.0.1']))
    os.environ['no_proxy'] = os.environ['NO_PROXY']
    import wandb
    torch.set_num_threads(2)
    torch.set_float32_matmul_precision('high')
    torch.manual_seed(args.seed)
    env = TrackingEnv(args.worlds)
    probe = Probe()
    policy = RslRlModelCfg(hidden_dims=(256,128,64),activation='elu',
        distribution_cfg=dict(class_name='GaussianDistribution',init_std=.45,std_type='log'))
    config = asdict(RslRlOnPolicyRunnerCfg(seed=args.seed,num_steps_per_env=32,
        max_iterations=args.iters,obs_groups={'actor':['policy'],'critic':['policy']},
        actor=policy,critic=RslRlModelCfg(hidden_dims=(256,128,64),activation='elu'),
        algorithm=RslRlPpoAlgorithmCfg(num_mini_batches=8),upload_model=False))
    runner = MjlabOnPolicyRunner(env,deepcopy(config),device=env.device)
    alg = runner.alg
    assert type(alg).__name__=='PPO'
    print(type(runner).__name__,type(alg),torch.cuda.get_device_name(),flush=True)
    out = args.out.resolve()
    out.mkdir(exist_ok=True,parents=True)
    config.update(gpu=torch.cuda.get_device_name(),num_envs=args.worlds,trajectory_mix=MIX,
        observation_dim=32,action_dim=7,init='random weights',rl_stack='MJLab 1.6.1 + RSL-RL PPO 5.4.2',
        method='PPO',neck='AK45-36 V3.0 KV80 24V',eyes='XM335-T323-T 11.1V (assumed)',
        limits_deg=LIMITS,kp=dyn.KP.tolist(),kd=dyn.KD.tolist(),armature=dyn.ARMATURE.tolist(),
        damping=dyn.DAMPING.tolist(),torque_cap_nm=dyn.TORQUE.tolist(),command_dps=150,
        gravity=-9.81,dt=DT,substeps=20,axis='p175 neutral calibrated at 1.85 m',
        stopping='3000 cap or 300 iterations without 0.001 eval reward gain after convergence, minimum 600 iters',
        objective='gaze + .5 worse_eye - .2 joint_limit - 2 guard, no allocation or timing rewards')
    (out/'config.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    initial = probe.measure(alg.actor.mlp)
    run = wandb.init(entity=os.getenv("WANDB_ENTITY"), project='KODA-Ball-Tracking',
        name=f'ppo-dynamics-A3-seed{args.seed}',tags=['PPO','scratch','AK45-36','XM335'],
        mode='disabled' if args.local else os.getenv('WANDB_MODE', 'disabled'),dir=str(out),save_code=False,
        settings=wandb.Settings(disable_git=True,init_timeout=75),config=config)
    print('W&B',run.url,flush=True)
    (out/'run.txt').write_text(f'{run.id}\n{run.url}\n',encoding='utf-8')
    history = (out/'history.jsonl').open('w',encoding='utf-8')
    def log(it,stats):
        row = dict(iteration=it,transitions=it*args.worlds*32,elapsed_s=time.perf_counter()-start,**stats)
        history.write(json.dumps(row,allow_nan=False)+'\n')
        history.flush()
        run.log(row,step=it)
        print('iter %4d %6.1fs'%(it,row['elapsed_s']), ' '.join(f'{k}={row[k]:.4g}' for k in
              ['train/reward','train/hit_pct','ppo/std','ppo/lr','step/steady_error_deg','step/settled_pct',
               'moving/mean_deg','coord/head_share_pct','physical/eye_lead_ms','eval/risk_pct'] if k in row),flush=True)
    best = reference = -np.inf
    improved = 0
    start = time.perf_counter()
    log(0,initial)
    obs = env.get_observations()
    alg.train_mode()
    for i in range(1,args.iters+1):
        with torch.inference_mode():
            for _ in range(config['num_steps_per_env']):
                obs,reward,dones,extras = env.step(alg.act(obs))
                alg.process_env_step(obs,reward,dones,extras)
            alg.compute_returns(obs)
        losses = alg.update()
        report = i in (1,5,10,25) or i%args.every==0 or i==args.iters
        if i%10==0 or report:
            vals = torch.stack(env.stats).mean(0).tolist()
            logs = dict(zip(('train/reward','train/mean_deg','train/hit_pct','train/risk_pct','train/limit','train/blink'),vals))
            logs.update({'ppo/'+k:v for k,v in losses.items()})
            logs.update({'ppo/lr':alg.learning_rate,'ppo/std':alg.actor.output_std.mean().item()})
            if report:
                logs.update(probe.measure(alg.actor.mlp))
                score = logs['eval/reward']
                if score>reference+.001:
                    reference,improved = score,i
                if score>best:
                    best = score
                    save(alg.actor.mlp.state_dict(),out/'policy.pt')
                    save(dict(**alg.save(),iteration=i),out/'best_ppo.pt')
                    (out/'best.json').write_text(json.dumps(dict(iteration=i,**logs),indent=2))
                    run.summary['best_iteration'] = i
                    run.summary['best_eval_reward'] = best
                save(dict(**alg.save(),iteration=i),out/'last_ppo.pt')
            log(i,logs)
        env.stats.clear()
        if report and i>=600 and i-improved>=300 and logs['step/settled_pct']>=99 and logs['moving/both_hit_pct']>=99:
            print('Stopping after 300 iterations on plateau at',i,flush=True)
            break
    # Independent test set for the selected policy. Never used to choose weights.
    alg.actor.mlp.load_state_dict(torch.load(out/'policy.pt',map_location=env.device,weights_only=True))
    final = Probe(n=512,seed=81133).measure(alg.actor.mlp,save=out/'test.npz')
    (out/'test.json').write_text(json.dumps(final,indent=2,allow_nan=False))
    run.summary.update({'test_'+k:v for k,v in final.items()})
    print('Completed', i,'iterations,',i*32*args.worlds,'transitions.',flush=True)
    history.close()
    run.finish()


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--worlds',type=int,default=4096)
    p.add_argument('--iters',type=int,default=3000)
    p.add_argument('--every',type=int,default=50)
    p.add_argument('--seed',type=int,default=47)
    p.add_argument('--local',action='store_true')
    p.add_argument('--out',type=Path,default=HERE)
    train(p.parse_args())
