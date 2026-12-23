use gpui::{IntoElement, ParentElement};
use ui::{List, ListBulletItem, prelude::*};

/// Centralized definitions for Zed AI plans
pub struct PlanDefinitions;

impl PlanDefinitions {
    pub fn free_plan(&self) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("使用自己的 AI API 密钥，提示次数不限"))
            .child(ListBulletItem::new("无限使用外部智能体"))
    }

    pub fn sign_in_upsell(&self) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("无限编辑预测"))
            .child(ListBulletItem::new("价值 5 美元的 GPT Luna 用量"))
            .child(ListBulletItem::new("无需信用卡"))
    }

    pub fn pro_trial(&self, period: bool) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("价值 5 美元的 GPT Luna 用量"))
            .child(ListBulletItem::new("无限编辑预测"))
            .when(period, |this| {
                this.child(ListBulletItem::new("自试用开始起 14 天，无需信用卡"))
            })
    }

    pub fn pro_plan(&self) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("Zed 智能体中价值 5 美元的 token"))
            .child(ListBulletItem::new("超出 5 美元后按用量计费"))
            .child(ListBulletItem::new("无限编辑预测"))
    }

    pub fn business_plan(&self) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("无限编辑预测"))
            .child(ListBulletItem::new("按用量计费"))
    }

    pub fn vip_plan(&self) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("无限编辑预测"))
            .child(ListBulletItem::new("Zed 智能体中的 token"))
    }

    pub fn student_plan(&self) -> impl IntoElement {
        List::new()
            .child(ListBulletItem::new("无限编辑预测"))
            .child(ListBulletItem::new("每月 10 美元 GPT Luna 额度"))
            .child(ListBulletItem::new("可选购额外用量包"))
    }
}
