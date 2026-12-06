--
-- PostgreSQL database dump
--

\restrict 9caftosQB3ZSYc3qXOhnkSzGC9wyJ7ICE0jQPHfkKH8SRC7gkkApHD31wdZaCDI

-- Dumped from database version 17.12
-- Dumped by pg_dump version 18.1

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Data for Name: auth_user; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_user (id, password, last_login, is_superuser, username, first_name, last_name, email, is_staff, is_active, date_joined) FROM stdin;
1	pbkdf2_sha256$1500000$xVi8TLST1wwQTur93GctO8$DYpcXkeJQ9mccM/wMQnP/vJwnENfVApuiabLpEg8SzY=	2026-12-05 17:52:09.978888+00	t	SuperUser1			super@gmail.com	t	t	2026-11-26 16:37:40.737746+00
20	pbkdf2_sha256$1500000$GosGBIMS8r3A2KWP3FoGD1$DyduxtQ3MlSnzHirIFKvAW7e48DbEHT3zkWvFKQN2bg=	\N	f	admin	System	Administrator	admin@sai.local	t	t	2026-12-06 09:25:40.306768+00
21	pbkdf2_sha256$1500000$bWPiyV9FHhM2XjjuEpffqG$dIOBBboPPikGlGeaBAQ6nbXgdvPiS7YBay99YUprH3s=	2026-12-06 16:55:16.570461+00	f	requester	Requestor		requester@sai.local	f	t	2026-12-06 09:25:44.338093+00
27	pbkdf2_sha256$1500000$vsu9puK0xofdQOOensrCAW$xOdpgPbLf2qtwN3qXyTNHG2T731itq8GECFfaQ6QDR8=	\N	f	procurement	Procurement	Specialist	procurement@sai.local	f	t	2026-12-06 16:57:33.299814+00
22	pbkdf2_sha256$1500000$TVMAy7xdR12F9OnaE3GI7B$uJVo/PPVN2BdEO2k3KWhd15g8eqOH11TijVbN3j+jgc=	\N	f	odm	ODM	Reviewer	odm@sai.local	f	t	2026-12-06 09:25:46.718697+00
23	pbkdf2_sha256$1500000$DhozXGBCOg0tVArTniAWHN$v2StjBiW3mbfoCgG96Z15/RU9SqsL5L1QadYhSDhCyQ=	2026-12-06 16:55:09.389295+00	f	sitelead	Site	Lead	sitelead@sai.local	f	t	2026-12-06 09:25:48.586681+00
24	pbkdf2_sha256$1500000$yqSyebjhqWkvVeLiG4yqiW$UV3DjuTilnuQXZ/2x21Fu89eTZZhkv3tBfsd5eJaa2A=	\N	f	strategiclead	Strategic	Lead	strategiclead@sai.local	f	t	2026-12-06 09:25:50.691855+00
25	pbkdf2_sha256$1500000$qrv2LMoaBqT7fZDZxFfxyI$4wuN8nRI/ntGdsNJEwgL3q6SaNPR/emiKSwBZdyBAvo=	\N	f	finance	Finance		finance@sai.local	f	t	2026-12-06 09:25:52.969844+00
26	pbkdf2_sha256$1500000$IjQfwlWoEFzwskbMhQNKn7$XdY/rn8q5PhWSHwygnaG0xOAXO79itt2AMLHyoMyiYY=	\N	f	store	Storekeeper		store@sai.local	f	t	2026-12-06 09:25:54.778578+00
28	pbkdf2_sha256$1500000$qUs2BECwbvz70VTFe5U7e8$QSSwQ+zYhGMyVNHsO5ph58074eoRYR0Q7bygktQZOn4=	\N	f	stockroomlead	Stockroom	Lead	stockroomlead@sai.local	f	t	2026-12-06 17:13:55.002893+00
\.


--
-- Data for Name: identity_tenant; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.identity_tenant (id, created_at, updated_at, public_id, code, name, default_currency, timezone, is_active) FROM stdin;
1	2026-12-06 09:25:28.094782+00	2026-12-06 09:25:28.094782+00	3dd33737-089e-40c0-8cb1-4ee9f0d148c6	sai	Sample Project	PHP	Asia/Manila	t
\.


--
-- Data for Name: audit_auditevent; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.audit_auditevent (id, created_at, updated_at, action, entity_type, entity_id, summary, before, after, correlation_id, actor_id, tenant_id) FROM stdin;
10	2026-12-06 16:54:35.610279+00	2026-12-06 16:54:35.610279+00	requisition.submitted	requisition	REQ-2026-9448E8	Submitted REQ-2026-9448E8	{}	{"status": "submitted"}		21	1
11	2026-12-06 16:54:36.108901+00	2026-12-06 16:54:36.108901+00	requisition.approved	requisition	REQ-2026-9448E8	Approved REQ-2026-9448E8	{}	{"status": "approved"}		22	1
\.


--
-- Data for Name: auth_group; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_group (id, name) FROM stdin;
1	system-administrator
2	enduser-maintenance-lead
3	pr-creator
4	odm
5	procurement-specialist
6	procurement-site-lead
7	procurement-strategic-lead
8	sic-stockroom-gr-creator
9	dct
10	accounting-finance
11	stockroom-lead
12	requestor
13	procurement-odm
14	finance
15	storekeeper
\.


--
-- Data for Name: django_content_type; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.django_content_type (id, app_label, model) FROM stdin;
1	admin	logentry
2	auth	group
3	auth	permission
4	auth	user
5	contenttypes	contenttype
6	sessions	session
7	accounts	department
8	accounts	userprofile
9	operations	auditlog
10	operations	delivery
11	operations	invoice
12	operations	issueslip
13	operations	material
14	operations	materialneed
15	operations	purchaseorder
16	operations	purchaserequest
17	operations	quotation
18	operations	supplier
19	operations	referencecounter
20	operations	stockmovement
21	operations	aireview
22	operations	attachment
23	operations	clientdecision
24	operations	compliancecheck
25	operations	compliancerule
26	operations	creditnote
27	operations	idempotencykey
28	operations	invoicematch
29	operations	materialbatch
30	operations	notification
31	operations	payment
32	operations	sapposting
33	operations	sappostingattempt
34	operations	stockadjustment
35	operations	stockallocation
36	operations	stockreservation
37	identity	site
38	identity	tenant
39	identity	userprofile
40	catalog	material
41	catalog	supplier
42	requisitions	requisition
43	requisitions	requisitionevent
44	requisitions	requisitionline
45	workflow	workflowtask
46	correspondence	aifeedback
47	correspondence	aigeneration
48	correspondence	aireview
49	correspondence	correspondence
50	correspondence	correspondenceevent
51	correspondence	correspondencerecipient
52	correspondence	correspondenceversion
53	correspondence	messagetemplate
54	correspondence	supplieralias
55	audit	auditevent
56	integrations	outboxevent
57	correspondence	aiusagedaily
58	sourcing	award
59	sourcing	quotation
60	sourcing	quotationline
61	sourcing	rfq
62	purchasing	poapproval
63	purchasing	purchaseorder
64	purchasing	purchaseorderline
65	receiving	delivery
66	receiving	deliveryline
67	receiving	inspection
68	receiving	nonconformance
69	inventory	stockbalance
70	inventory	stockmovement
71	inventory	warehouse
\.


--
-- Data for Name: auth_permission; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_permission (id, name, content_type_id, codename) FROM stdin;
1	Can add log entry	1	add_logentry
2	Can change log entry	1	change_logentry
3	Can delete log entry	1	delete_logentry
4	Can view log entry	1	view_logentry
5	Can add permission	3	add_permission
6	Can change permission	3	change_permission
7	Can delete permission	3	delete_permission
8	Can view permission	3	view_permission
9	Can add group	2	add_group
10	Can change group	2	change_group
11	Can delete group	2	delete_group
12	Can view group	2	view_group
13	Can add user	4	add_user
14	Can change user	4	change_user
15	Can delete user	4	delete_user
16	Can view user	4	view_user
17	Can add content type	5	add_contenttype
18	Can change content type	5	change_contenttype
19	Can delete content type	5	delete_contenttype
20	Can view content type	5	view_contenttype
21	Can add session	6	add_session
22	Can change session	6	change_session
23	Can delete session	6	delete_session
24	Can view session	6	view_session
25	Can add department	7	add_department
26	Can change department	7	change_department
27	Can delete department	7	delete_department
28	Can view department	7	view_department
29	Can add user profile	8	add_userprofile
30	Can change user profile	8	change_userprofile
31	Can delete user profile	8	delete_userprofile
32	Can view user profile	8	view_userprofile
33	Can add material	13	add_material
34	Can change material	13	change_material
35	Can delete material	13	delete_material
36	Can view material	13	view_material
37	Can add supplier	18	add_supplier
38	Can change supplier	18	change_supplier
39	Can delete supplier	18	delete_supplier
40	Can view supplier	18	view_supplier
41	Can add audit log	9	add_auditlog
42	Can change audit log	9	change_auditlog
43	Can delete audit log	9	delete_auditlog
44	Can view audit log	9	view_auditlog
45	Can add delivery	10	add_delivery
46	Can change delivery	10	change_delivery
47	Can delete delivery	10	delete_delivery
48	Can view delivery	10	view_delivery
49	Can add material need	14	add_materialneed
50	Can change material need	14	change_materialneed
51	Can delete material need	14	delete_materialneed
52	Can view material need	14	view_materialneed
53	Can add issue slip	12	add_issueslip
54	Can change issue slip	12	change_issueslip
55	Can delete issue slip	12	delete_issueslip
56	Can view issue slip	12	view_issueslip
57	Can add purchase order	15	add_purchaseorder
58	Can change purchase order	15	change_purchaseorder
59	Can delete purchase order	15	delete_purchaseorder
60	Can view purchase order	15	view_purchaseorder
61	Can add invoice	11	add_invoice
62	Can change invoice	11	change_invoice
63	Can delete invoice	11	delete_invoice
64	Can view invoice	11	view_invoice
65	Can add purchase request	16	add_purchaserequest
66	Can change purchase request	16	change_purchaserequest
67	Can delete purchase request	16	delete_purchaserequest
68	Can view purchase request	16	view_purchaserequest
69	Can add quotation	17	add_quotation
70	Can change quotation	17	change_quotation
71	Can delete quotation	17	delete_quotation
72	Can view quotation	17	view_quotation
73	Can add reference counter	19	add_referencecounter
74	Can change reference counter	19	change_referencecounter
75	Can delete reference counter	19	delete_referencecounter
76	Can view reference counter	19	view_referencecounter
77	Can add stock movement	20	add_stockmovement
78	Can change stock movement	20	change_stockmovement
79	Can delete stock movement	20	delete_stockmovement
80	Can view stock movement	20	view_stockmovement
81	Can add ai review	21	add_aireview
82	Can change ai review	21	change_aireview
83	Can delete ai review	21	delete_aireview
84	Can view ai review	21	view_aireview
85	Can add attachment	22	add_attachment
86	Can change attachment	22	change_attachment
87	Can delete attachment	22	delete_attachment
88	Can view attachment	22	view_attachment
89	Can add client decision	23	add_clientdecision
90	Can change client decision	23	change_clientdecision
91	Can delete client decision	23	delete_clientdecision
92	Can view client decision	23	view_clientdecision
93	Can add compliance check	24	add_compliancecheck
94	Can change compliance check	24	change_compliancecheck
95	Can delete compliance check	24	delete_compliancecheck
96	Can view compliance check	24	view_compliancecheck
97	Can add compliance rule	25	add_compliancerule
98	Can change compliance rule	25	change_compliancerule
99	Can delete compliance rule	25	delete_compliancerule
100	Can view compliance rule	25	view_compliancerule
101	Can add credit note	26	add_creditnote
102	Can change credit note	26	change_creditnote
103	Can delete credit note	26	delete_creditnote
104	Can view credit note	26	view_creditnote
105	Can add idempotency key	27	add_idempotencykey
106	Can change idempotency key	27	change_idempotencykey
107	Can delete idempotency key	27	delete_idempotencykey
108	Can view idempotency key	27	view_idempotencykey
109	Can add invoice match	28	add_invoicematch
110	Can change invoice match	28	change_invoicematch
111	Can delete invoice match	28	delete_invoicematch
112	Can view invoice match	28	view_invoicematch
113	Can add material batch	29	add_materialbatch
114	Can change material batch	29	change_materialbatch
115	Can delete material batch	29	delete_materialbatch
116	Can view material batch	29	view_materialbatch
117	Can add notification	30	add_notification
118	Can change notification	30	change_notification
119	Can delete notification	30	delete_notification
120	Can view notification	30	view_notification
121	Can add payment	31	add_payment
122	Can change payment	31	change_payment
123	Can delete payment	31	delete_payment
124	Can view payment	31	view_payment
125	Can add sap posting	32	add_sapposting
126	Can change sap posting	32	change_sapposting
127	Can delete sap posting	32	delete_sapposting
128	Can view sap posting	32	view_sapposting
129	Can add stock adjustment	34	add_stockadjustment
130	Can change stock adjustment	34	change_stockadjustment
131	Can delete stock adjustment	34	delete_stockadjustment
132	Can view stock adjustment	34	view_stockadjustment
133	Can add stock allocation	35	add_stockallocation
134	Can change stock allocation	35	change_stockallocation
135	Can delete stock allocation	35	delete_stockallocation
136	Can view stock allocation	35	view_stockallocation
137	Can add stock reservation	36	add_stockreservation
138	Can change stock reservation	36	change_stockreservation
139	Can delete stock reservation	36	delete_stockreservation
140	Can view stock reservation	36	view_stockreservation
141	Can add sap posting attempt	33	add_sappostingattempt
142	Can change sap posting attempt	33	change_sappostingattempt
143	Can delete sap posting attempt	33	delete_sappostingattempt
144	Can view sap posting attempt	33	view_sappostingattempt
145	Can add tenant	38	add_tenant
146	Can change tenant	38	change_tenant
147	Can delete tenant	38	delete_tenant
148	Can view tenant	38	view_tenant
149	Can add site	37	add_site
150	Can change site	37	change_site
151	Can delete site	37	delete_site
152	Can view site	37	view_site
153	Can add user profile	39	add_userprofile
154	Can change user profile	39	change_userprofile
155	Can delete user profile	39	delete_userprofile
156	Can view user profile	39	view_userprofile
157	Can add material	40	add_material
158	Can change material	40	change_material
159	Can delete material	40	delete_material
160	Can view material	40	view_material
161	Can add supplier	41	add_supplier
162	Can change supplier	41	change_supplier
163	Can delete supplier	41	delete_supplier
164	Can view supplier	41	view_supplier
165	Can add requisition	42	add_requisition
166	Can change requisition	42	change_requisition
167	Can delete requisition	42	delete_requisition
168	Can view requisition	42	view_requisition
169	Can add requisition event	43	add_requisitionevent
170	Can change requisition event	43	change_requisitionevent
171	Can delete requisition event	43	delete_requisitionevent
172	Can view requisition event	43	view_requisitionevent
173	Can add requisition line	44	add_requisitionline
174	Can change requisition line	44	change_requisitionline
175	Can delete requisition line	44	delete_requisitionline
176	Can view requisition line	44	view_requisitionline
177	Can add workflow task	45	add_workflowtask
178	Can change workflow task	45	change_workflowtask
179	Can delete workflow task	45	delete_workflowtask
180	Can view workflow task	45	view_workflowtask
181	Can add ai generation	47	add_aigeneration
182	Can change ai generation	47	change_aigeneration
183	Can delete ai generation	47	delete_aigeneration
184	Can view ai generation	47	view_aigeneration
185	Can add ai feedback	46	add_aifeedback
186	Can change ai feedback	46	change_aifeedback
187	Can delete ai feedback	46	delete_aifeedback
188	Can view ai feedback	46	view_aifeedback
189	Can add correspondence	49	add_correspondence
190	Can change correspondence	49	change_correspondence
191	Can delete correspondence	49	delete_correspondence
192	Can view correspondence	49	view_correspondence
193	Can add correspondence event	50	add_correspondenceevent
194	Can change correspondence event	50	change_correspondenceevent
195	Can delete correspondence event	50	delete_correspondenceevent
196	Can view correspondence event	50	view_correspondenceevent
197	Can add correspondence recipient	51	add_correspondencerecipient
198	Can change correspondence recipient	51	change_correspondencerecipient
199	Can delete correspondence recipient	51	delete_correspondencerecipient
200	Can view correspondence recipient	51	view_correspondencerecipient
201	Can add correspondence version	52	add_correspondenceversion
202	Can change correspondence version	52	change_correspondenceversion
203	Can delete correspondence version	52	delete_correspondenceversion
204	Can view correspondence version	52	view_correspondenceversion
205	Can add ai review	48	add_aireview
206	Can change ai review	48	change_aireview
207	Can delete ai review	48	delete_aireview
208	Can view ai review	48	view_aireview
209	Can add message template	53	add_messagetemplate
210	Can change message template	53	change_messagetemplate
211	Can delete message template	53	delete_messagetemplate
212	Can view message template	53	view_messagetemplate
213	Can add supplier alias	54	add_supplieralias
214	Can change supplier alias	54	change_supplieralias
215	Can delete supplier alias	54	delete_supplieralias
216	Can view supplier alias	54	view_supplieralias
217	Can add audit event	55	add_auditevent
218	Can change audit event	55	change_auditevent
219	Can delete audit event	55	delete_auditevent
220	Can view audit event	55	view_auditevent
221	Can add outbox event	56	add_outboxevent
222	Can change outbox event	56	change_outboxevent
223	Can delete outbox event	56	delete_outboxevent
224	Can view outbox event	56	view_outboxevent
225	Can add ai usage daily	57	add_aiusagedaily
226	Can change ai usage daily	57	change_aiusagedaily
227	Can delete ai usage daily	57	delete_aiusagedaily
228	Can view ai usage daily	57	view_aiusagedaily
229	Can add rfq	61	add_rfq
230	Can change rfq	61	change_rfq
231	Can delete rfq	61	delete_rfq
232	Can view rfq	61	view_rfq
233	Can add quotation	59	add_quotation
234	Can change quotation	59	change_quotation
235	Can delete quotation	59	delete_quotation
236	Can view quotation	59	view_quotation
237	Can add award	58	add_award
238	Can change award	58	change_award
239	Can delete award	58	delete_award
240	Can view award	58	view_award
241	Can add quotation line	60	add_quotationline
242	Can change quotation line	60	change_quotationline
243	Can delete quotation line	60	delete_quotationline
244	Can view quotation line	60	view_quotationline
245	Can add purchase order	63	add_purchaseorder
246	Can change purchase order	63	change_purchaseorder
247	Can delete purchase order	63	delete_purchaseorder
248	Can view purchase order	63	view_purchaseorder
249	Can add purchase order line	64	add_purchaseorderline
250	Can change purchase order line	64	change_purchaseorderline
251	Can delete purchase order line	64	delete_purchaseorderline
252	Can view purchase order line	64	view_purchaseorderline
253	Can add po approval	62	add_poapproval
254	Can change po approval	62	change_poapproval
255	Can delete po approval	62	delete_poapproval
256	Can view po approval	62	view_poapproval
257	Can add delivery	65	add_delivery
258	Can change delivery	65	change_delivery
259	Can delete delivery	65	delete_delivery
260	Can view delivery	65	view_delivery
261	Can add delivery line	66	add_deliveryline
262	Can change delivery line	66	change_deliveryline
263	Can delete delivery line	66	delete_deliveryline
264	Can view delivery line	66	view_deliveryline
265	Can add inspection	67	add_inspection
266	Can change inspection	67	change_inspection
267	Can delete inspection	67	delete_inspection
268	Can view inspection	67	view_inspection
269	Can add non conformance	68	add_nonconformance
270	Can change non conformance	68	change_nonconformance
271	Can delete non conformance	68	delete_nonconformance
272	Can view non conformance	68	view_nonconformance
273	Can add warehouse	71	add_warehouse
274	Can change warehouse	71	change_warehouse
275	Can delete warehouse	71	delete_warehouse
276	Can view warehouse	71	view_warehouse
277	Can add stock movement	70	add_stockmovement
278	Can change stock movement	70	change_stockmovement
279	Can delete stock movement	70	delete_stockmovement
280	Can view stock movement	70	view_stockmovement
281	Can add stock balance	69	add_stockbalance
282	Can change stock balance	69	change_stockbalance
283	Can delete stock balance	69	delete_stockbalance
284	Can view stock balance	69	view_stockbalance
\.


--
-- Data for Name: auth_group_permissions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_group_permissions (id, group_id, permission_id) FROM stdin;
\.


--
-- Data for Name: auth_user_groups; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_user_groups (id, user_id, group_id) FROM stdin;
82	20	1
83	21	12
84	22	13
85	23	6
86	24	7
87	25	14
88	26	15
91	27	5
113	28	11
\.


--
-- Data for Name: auth_user_user_permissions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_user_user_permissions (id, user_id, permission_id) FROM stdin;
\.


--
-- Data for Name: catalog_material; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.catalog_material (id, created_at, updated_at, public_id, code, name, description, unit, is_non_standard, is_active, tenant_id) FROM stdin;
1	2026-12-06 09:25:29.011978+00	2026-12-06 09:25:29.011978+00	b5cb0ee4-95f4-4494-950e-ba8003ef3315	MAT-001	Bearing assembly	Standard line spare part	pc	f	t	1
2	2026-12-06 09:25:29.310002+00	2026-12-06 09:25:29.310002+00	36f6fc53-8d35-4b22-bfaf-b30337814d64	MAT-002	Custom mounting bracket	Non-standard fabricated part	pc	t	t	1
\.


--
-- Data for Name: catalog_supplier; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.catalog_supplier (id, created_at, updated_at, public_id, code, name, contact_name, contact_email, contact_phone, payment_terms, is_active, tenant_id) FROM stdin;
1	2026-12-06 09:25:28.707935+00	2026-12-06 09:25:28.707935+00	9d82116f-d7e9-4ed9-961f-09efcc865bdd	supplier-a	Supplier A	Supplier A Contact	supplier-a@example.invalid		30 days	t	1
\.


--
-- Data for Name: correspondence_messagetemplate; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_messagetemplate (id, created_at, updated_at, public_id, key, name, channel, subject_template, body_template, requires_approval, is_active, tenant_id) FROM stdin;
1	2026-12-06 09:25:29.586354+00	2026-12-06 09:25:29.586354+00	926718f4-e65b-418e-ab42-5bb39cfd1fa3	requisition_approved	Requisition approved	email	Requisition {{ reference }} approved	Dear {{ requester_name }},\n\nYour requisition {{ reference }} has been approved.\n\nItems:\n{{ line_summary }}\n\nNeeded by: {{ needed_by }}\n\nRegards,\nProcurement	t	t	1
2	2026-12-06 09:25:30.479645+00	2026-12-06 09:25:30.479645+00	f896e18b-1552-4c6f-9213-677803829e0d	requisition_returned	Requisition returned for information	email	Additional information needed for {{ reference }}	Dear {{ requester_name }},\n\nRequisition {{ reference }} needs your attention before it can continue:\n\n{{ note }}\n\nPlease update the request and resubmit it.\n\nRegards,\nProcurement	t	t	1
3	2026-12-06 09:25:31.445329+00	2026-12-06 09:25:31.445329+00	2dcaa4f2-d647-4faa-af3b-2e32b3aab77c	requisition_rejected	Requisition rejected	email	Requisition {{ reference }} rejected	Dear {{ requester_name }},\n\nRequisition {{ reference }} was not approved.\n\nReason: {{ note }}\n\nYou may revise the request through the approved route.\n\nRegards,\nProcurement	t	t	1
4	2026-12-06 09:25:32.951152+00	2026-12-06 09:25:32.951152+00	56b0937c-56df-417c-99ee-e9a5d66b3b98	supplier_follow_up	Supplier follow-up	email	Follow-up on {{ reference }}	Dear {{ supplier_alias }},\n\nWe are following up on {{ reference }}. Please confirm the outstanding details by {{ needed_by }}.\n\nRegards,\nProcurement	t	t	1
5	2026-12-06 09:25:34.407759+00	2026-12-06 09:25:34.407759+00	e6f93521-8724-4836-9f13-cdb38608f4cf	general_message	General message	email	Update on {{ reference }}	Dear {{ requester_name }},\n\n{{ note }}\n\nReference: {{ reference }}\n\nRegards,\nProcurement	t	t	1
\.


--
-- Data for Name: correspondence_correspondence; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_correspondence (id, created_at, updated_at, public_id, type, channel, direction, subject, body, status, language, tone, entity_type, entity_id, sent_at, external_message_id, metadata, approved_by_id, created_by_id, tenant_id, template_id) FROM stdin;
\.


--
-- Data for Name: correspondence_aigeneration; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_aigeneration (id, created_at, updated_at, mode, provider, model_name, prompt_hash, context_hash, context, output_text, output_json, status, error, tokens_in, tokens_out, latency_ms, cost, tenant_id, correspondence_id) FROM stdin;
\.


--
-- Data for Name: correspondence_aifeedback; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_aifeedback (id, created_at, updated_at, accepted, rating, edited_text, reason, user_id, generation_id) FROM stdin;
\.


--
-- Data for Name: correspondence_correspondenceversion; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_correspondenceversion (id, created_at, updated_at, version_no, subject, body, source, correspondence_id, created_by_id) FROM stdin;
\.


--
-- Data for Name: correspondence_aireview; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_aireview (id, created_at, updated_at, verdict, issues, suggested_edits, policy_flags, reviewer_type, generation_id, reviewer_id, tenant_id, correspondence_version_id) FROM stdin;
\.


--
-- Data for Name: correspondence_aiusagedaily; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_aiusagedaily (id, usage_date, mode, provider, model_name, requests, tokens_in, tokens_out, cost, tenant_id) FROM stdin;
\.


--
-- Data for Name: correspondence_correspondenceevent; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_correspondenceevent (id, created_at, updated_at, action, note, metadata, actor_id, correspondence_id) FROM stdin;
\.


--
-- Data for Name: correspondence_correspondencerecipient; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_correspondencerecipient (id, created_at, updated_at, recipient_type, name, email, phone, role, correspondence_id) FROM stdin;
\.


--
-- Data for Name: correspondence_supplieralias; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.correspondence_supplieralias (id, created_at, updated_at, campaign, alias, supplier_id, tenant_id) FROM stdin;
1	2026-12-06 10:00:47.578784+00	2026-12-06 10:00:47.578784+00	default	Supplier A	1	1
\.


--
-- Data for Name: django_admin_log; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.django_admin_log (id, action_time, object_id, object_repr, action_flag, change_message, content_type_id, user_id) FROM stdin;
1	2026-11-26 16:43:38.41015+00	2	test_procurement_site_lead	1	[{"added": {}}]	4	1
2	2026-11-26 16:45:56.534007+00	3	test_procurement_strategic_lead	1	[{"added": {}}]	4	1
3	2026-11-26 16:46:13.344071+00	3	test_procurement_strategic_lead	2	[]	4	1
4	2026-11-26 16:46:32.147012+00	4	test_sic_stockroom_gr_creator	1	[{"added": {}}]	4	1
5	2026-11-26 16:47:53.103078+00	5	test_dct	1	[{"added": {}}]	4	1
6	2026-11-26 16:48:51.885988+00	6	test_accounting_finance	1	[{"added": {}}]	4	1
7	2026-11-26 16:49:03.854548+00	6	test_accounting_finance	2	[]	4	1
8	2026-11-26 16:49:22.481527+00	7	test_odm	1	[{"added": {}}]	4	1
9	2026-11-26 16:49:48.294107+00	8	test_procurement_specialist	1	[{"added": {}}]	4	1
10	2026-11-26 16:50:08.368067+00	9	test_pr_creator	1	[{"added": {}}]	4	1
11	2026-11-26 16:50:43.832963+00	10	test_enduser_maintenance_lead	1	[{"added": {}}]	4	1
12	2026-11-26 16:51:00.28424+00	11	test_system_administrator	1	[{"added": {}}]	4	1
13	2026-11-28 03:28:07.576311+00	10	test_enduser_maintenance_lead	2	[{"changed": {"fields": ["User permissions"]}}]	4	1
14	2026-11-28 03:30:07.482548+00	9	test_pr_creator	2	[{"changed": {"fields": ["User permissions"]}}]	4	1
15	2026-11-28 03:31:04.00658+00	7	test_odm	2	[{"changed": {"fields": ["User permissions"]}}]	4	1
16	2026-11-28 03:36:33.640325+00	1	123T3st - department_test1	1	[{"added": {}}]	7	1
17	2026-11-28 03:37:43.732397+00	2	123Test2 - Department_Test2	1	[{"added": {}}]	7	1
18	2026-11-28 03:39:05.882124+00	1	material_test_1 - material_testing	1	[{"added": {}}]	13	1
19	2026-11-30 06:01:25.755931+00	3	DEMO-D01 - DEMO - Maintenance	1	[{"added": {}}]	7	1
20	2026-11-30 06:01:47.666453+00	4	DEMO-D02 - DEMO - Production	1	[{"added": {}}]	7	1
21	2026-11-30 06:02:12.138003+00	5	DEMO-D03 - DEMO - Utilities	1	[{"added": {}}]	7	1
22	2026-11-30 06:02:28.747415+00	6	DEMO-D04 - DEMO - Facilities	1	[{"added": {}}]	7	1
23	2026-11-30 06:02:42.0578+00	7	DEMO-D05 - DEMO - Quality Assurance	1	[{"added": {}}]	7	1
24	2026-11-30 06:02:53.107207+00	8	DEMO-D06 - DEMO - Warehouse	1	[{"added": {}}]	7	1
25	2026-11-30 06:05:02.700748+00	1	DEMO Supplier 001 - Mechanical	1	[{"added": {}}]	18	1
26	2026-11-30 06:05:54.141008+00	2	DEMO Supplier 002 - Electrical	1	[{"added": {}}]	18	1
27	2026-11-30 06:06:12.545229+00	3	DEMO Supplier 003 - Filtration and Lubricants	1	[{"added": {}}]	18	1
28	2026-11-30 06:06:30.454511+00	4	DEMO Supplier 004 - Hose and Seals	1	[{"added": {}}]	18	1
29	2026-11-30 06:06:48.329449+00	5	DEMO Supplier 005 - Safety Supplies	1	[{"added": {}}]	18	1
30	2026-11-30 06:08:28.646942+00	2	DEMO-MAT-001 - Sealed roller bearing 6305-2RS	1	[{"added": {}}]	13	1
31	2026-11-30 06:08:51.125737+00	3	DEMO-MAT-002 - A-section V-belt A-42	1	[{"added": {}}]	13	1
32	2026-11-30 06:09:08.796335+00	4	DEMO-MAT-003 - Air filter element, 10 micron	1	[{"added": {}}]	13	1
33	2026-11-30 06:09:30.43406+00	5	DEMO-MAT-004 - EP2 grease cartridge, 400 g	1	[{"added": {}}]	13	1
34	2026-11-30 06:09:53.194106+00	6	DEMO-MAT-005 - Nitrile gloves, box of 100	1	[{"added": {}}]	13	1
35	2026-11-30 06:10:09.356713+00	7	DEMO-MAT-006 - M8 stainless hex bolt	1	[{"added": {}}]	13	1
36	2026-11-30 06:10:33.84428+00	8	DEMO-MAT-007 - 24V control contactor	1	[{"added": {}}]	13	1
37	2026-11-30 06:10:57.148606+00	9	DEMO-MAT-008 - Industrial LED tube, 120 cm	1	[{"added": {}}]	13	1
38	2026-11-30 06:11:22.955955+00	10	DEMO-MAT-009 - Flexible hydraulic hose, 3/4 in	1	[{"added": {}}]	13	1
39	2026-11-30 06:11:36.196616+00	11	DEMO-MAT-0010 - Pump filter element	1	[{"added": {}}]	13	1
40	2026-11-30 06:12:11.718946+00	1	MR-2026-000001	3		14	1
41	2026-11-30 06:12:25.895588+00	1	material_test_1 - material_testing	3		13	1
42	2026-11-30 06:12:42.037331+00	1	123T3st - department_test1	3		7	1
43	2026-11-30 06:12:42.037445+00	2	123Test2 - Department_Test2	3		7	1
44	2026-11-30 07:16:25.202246+00	6	DEMO Supplier 006 - Bearings and Power Transmission	1	[{"added": {}}]	18	1
\.


--
-- Data for Name: django_migrations; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.django_migrations (id, app, name, applied) FROM stdin;
1	contenttypes	0001_initial	2026-11-26 16:12:40.478003+00
2	auth	0001_initial	2026-11-26 16:12:42.764976+00
4	admin	0001_initial	2026-11-26 16:12:44.21058+00
5	admin	0002_logentry_remove_auto_add	2026-11-26 16:12:44.292572+00
6	admin	0003_logentry_add_action_flag_choices	2026-11-26 16:12:44.520405+00
7	contenttypes	0002_remove_content_type_name	2026-11-26 16:12:44.990041+00
8	auth	0002_alter_permission_name_max_length	2026-11-26 16:12:45.299261+00
9	auth	0003_alter_user_email_max_length	2026-11-26 16:12:45.604563+00
10	auth	0004_alter_user_username_opts	2026-11-26 16:12:45.759058+00
11	auth	0005_alter_user_last_login_null	2026-11-26 16:12:46.13309+00
12	auth	0006_require_contenttypes_0002	2026-11-26 16:12:46.282733+00
13	auth	0007_alter_validators_add_error_messages	2026-11-26 16:12:46.508842+00
14	auth	0008_alter_user_username_max_length	2026-11-26 16:12:46.892177+00
15	auth	0009_alter_user_last_name_max_length	2026-11-26 16:12:47.195978+00
16	auth	0010_alter_group_name_max_length	2026-11-26 16:12:47.499008+00
17	auth	0011_update_proxy_permissions	2026-11-26 16:12:47.653399+00
18	auth	0012_alter_user_first_name_max_length	2026-11-26 16:12:48.030247+00
21	sessions	0001_initial	2026-11-26 16:12:56.670061+00
33	identity	0001_initial	2026-12-06 09:24:26.132205+00
34	audit	0001_initial	2026-12-06 09:24:26.848287+00
35	catalog	0001_initial	2026-12-06 09:24:27.792531+00
36	correspondence	0001_initial	2026-12-06 09:24:33.025088+00
37	requisitions	0001_initial	2026-12-06 09:24:35.200244+00
38	workflow	0001_initial	2026-12-06 09:24:36.0083+00
39	integrations	0001_initial	2026-12-06 09:35:51.453544+00
40	correspondence	0002_aiusagedaily	2026-12-06 09:53:42.214639+00
41	requisitions	0002_requisitionline_item_type_and_more	2026-12-06 10:07:05.508326+00
42	requisitions	0003_alter_requisition_status	2026-12-06 16:54:04.585351+00
43	sourcing	0001_initial	2026-12-06 16:54:07.862396+00
44	purchasing	0001_initial	2026-12-06 16:54:08.812938+00
45	purchasing	0002_initial	2026-12-06 16:54:11.0764+00
46	inventory	0001_initial	2026-12-06 17:00:17.658835+00
47	receiving	0001_initial	2026-12-06 17:00:20.534333+00
48	purchasing	0003_alter_purchaseorder_status	2026-12-06 17:03:02.321307+00
49	receiving	0002_alter_delivery_status	2026-12-06 17:13:34.317208+00
50	requisitions	0004_requisition_approval_bypassed_requisition_is_urgent_and_more	2026-12-06 17:25:37.236387+00
\.


--
-- Data for Name: django_session; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.django_session (session_key, session_data, expire_date) FROM stdin;
vypcehe4gspqprkposu1vl5yshsyiajw	.eJxVjEEOwiAQRe_C2hCgnQm4dO8ZyMCMUjU0Ke3KeHdp0oVu_3vvv1WkbS1xa7LEidVZWXX63RLlp9Qd8IPqfdZ5rusyJb0r-qBNX2eW1-Vw_w4KtdJrYCPorRiLhOLBe0rgEcAx3-wQsocOByBkCGgCOzbYNQqjY4FRfb7HcTb5:1xXNB9:nWLbiPpYITPGXhR8aF0qnbA--tF8WZsvUvJPfQC9v5s	2026-12-12 18:29:43.877366+00
cj07tkqs62gko2iq9q6b1u4x3om1sute	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xWe4a:G64mcuH5y7O5GzMT0I6AqOrR49fYXXaYGxNJz2sM-k0	2026-12-10 18:19:56.225207+00
zsird6g8hn81ijms57hyao9y9psi8adz	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xWumt:Lx8RttUpZXuLb-3VNAzkfMbufWpYu9D8K_HhrPxHZEU	2026-12-11 12:10:47.101761+00
nstevug1yeaxv4qlsj4hz1rd0023fkpv	.eJxVjEEOwiAQAP_C2RAoCxSP3vsGsrAgVQNJaU_GvxuSHvQ6M5k383jsxR89bX4ldmVSsssvDBifqQ5DD6z3xmOr-7YGPhJ-2s6XRul1O9u_QcFexndWQFqSSJAsGGUII2pwKhgQJlshQVGeXdRZTWREmEBaCyFkFM5GYp8v6z03ng:1xY02x:is2vO2fyuga1_G2iYue3Yc4Wrt7V3AJxctQ_x_KEB8E	2026-12-14 11:59:51.828652+00
wh12pmxfn4gbgiwhq6mx1o4qhu0m1mpp	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xZsmr:ziKiRamshfopk-YntQ7hEtpbQ2FgweQVjUQv4pUzbPo	2026-12-19 16:39:01.315681+00
p3viqosqsa7sk1ist4pgxa8otnijurg6	.eJxVjEEOwiAQRe_C2hCgnQm4dO8ZyMCMUjU0Ke3KeHdp0oVu_3vvv1WkbS1xa7LEidVZWXX63RLlp9Qd8IPqfdZ5rusyJb0r-qBNX2eW1-Vw_w4KtdJrYCPorRiLhOLBe0rgEcAx3-wQsocOByBkCGgCOzbYNQqjY4FRfb7HcTb5:1xXvJC:_tPSAjHON4LbNngWjxPru1vWmicZJ9DsrIS9AtiBpuE	2026-12-14 06:56:18.065868+00
jq0nvrslakd7ur33qklytr2ocoe6jab5	.eJxVjEEOwiAQRe_C2pCZwkBx6d4zkClDpWpoUtqV8e7apAvd_vfef6nI21ri1vISJ1Fn5dXpdxs4PXLdgdy53mad5rou06B3RR-06ess-Xk53L-Dwq186w7FMQRMPht0QgQgI7M3BrwNVkbKiYI3Qj36zlJwBGjBQU-JGUm9P8GkNn0:1xYdIJ:A4xQwOuTIiPztGRlglA9tXGIpkp5W5O2Noz3gjUFgdc	2026-12-16 05:54:19.047051+00
vv155hrotytriikrdc03bwy2tjbt2lz1	.eJxVjEEOwiAQRe_C2hCGdqC4dO8ZyNAZpWogKe3KeHfbpAvd_vfef6tI65Lj2mSOE6uzsqBOv2Oi8SllJ_ygcq96rGWZp6R3RR-06WtleV0O9-8gU8tb7VygkJCFE4qgGYCkN9bwwAiASETCfnMcB4MePNzQjKlDCh2h7dXnCxSWN_0:1xa8X7:qeKCD199jcNUWIAVUYRMTwF_VH0VETOTF-ncACkw_Zo	2026-12-20 09:27:49.517381+00
25zw42pxnqpxobnvk7tu7qtgvccxj6z8	.eJxVjEEOwiAQRe_C2hCGdqC4dO8ZyNAZpWogKe3KeHfbpAvd_vfef6tI65Lj2mSOE6uzsqBOv2Oi8SllJ_ygcq96rGWZp6R3RR-06WtleV0O9-8gU8tb7VygkJCFE4qgGYCkN9bwwAiASETCfnMcB4MePNzQjKlDCh2h7dXnCxSWN_0:1xa8XV:Nj2Q9ooGctCt_kzlzBTEx7atNxypmSxmsgO4VvuLLbs	2026-12-20 09:28:13.023146+00
5w0p8eqyygh4ku967ehyhs2lvk9yc7ef	.eJxVjEEOwiAQRe_C2hCGdqC4dO8ZyNAZpWogKe3KeHfbpAvd_vfef6tI65Lj2mSOE6uzsqBOv2Oi8SllJ_ygcq96rGWZp6R3RR-06WtleV0O9-8gU8tb7VygkJCFE4qgGYCkN9bwwAiASETCfnMcB4MePNzQjKlDCh2h7dXnCxSWN_0:1xa8YP:CYbSElT7mtnAypDgIwM8gvM3mFe6biVX8G-ACFmZAYg	2026-12-20 09:29:09.237949+00
buq7115vd7em4jtxzf49act5q0z0qlgx	.eJxVjDEKwzAMAP-iuRhbwomdsXvfECTLrtOWBOJkKv17CWRo17vj3jDyvtVxb3kdJ4UBnIXLLxROzzwfRh883xeTlnlbJzFHYk7bzG3R_Lqe7d-gcqswAAp1QZUisQsYOAdPViyX0nsqYi0pekxeVZUZMXsXsZBI38XOJgefLwUIOBo:1xZmnq:BKlDqmU6b3zbb_OPCw2EY9F6gy5Mg_sy90uMS55tPcM	2026-12-19 10:15:38.802221+00
bws4l4u97rwphsft70omnf4vekgffq1c	.eJxVjMsOwiAQAP9lz4ZAeQg9eu83NMsuSNVAUtqT8d9Nkx70OjOZN8y4b2Xee1rnhWGEAJdfFpGeqR6CH1jvTVCr27pEcSTitF1MjdPrdrZ_g4K9wAgqeJRm8EraTFlK77xxxgVUqAMr653UHFU2mK48UFaZA9pImhMRSgOfL8MAN_s:1xX9LC:x1P5295QodSm8ApNnl5m3oBVaKmG6u8Eng5XUC9omd4	2026-12-12 03:43:10.704329+00
4hr30lu5pm3fdn7qxcrqwsrn4j29u4cu	.eJxVjEEOwiAQRe_C2hCGdqC4dO8ZyNAZpWogKe3KeHfbpAvd_vfef6tI65Lj2mSOE6uzsqBOv2Oi8SllJ_ygcq96rGWZp6R3RR-06WtleV0O9-8gU8tb7VygkJCFE4qgGYCkN9bwwAiASETCfnMcB4MePNzQjKlDCh2h7dXnCxSWN_0:1xa8bz:VUG8ggXkmbozg_ieWTf6xUiUtncK4jZ4O6PHRM5DkJg	2026-12-20 09:32:51.14415+00
5kj8jjxaetu5go90xqs25unhqmd177d6	.eJxVjDsOwyAQRO9CHSHYFRhSps8ZrF0WgpMIS_5UVu4eW3KRTDnvzWyqp3Wp_TrnqR9EXZU16vJbMqVXbgeRJ7XHqNPYlmlgfSj6pLO-j5Lft9P9O6g0130NjD6IYESyAQLl4NCwoVI6h4WNQQEHyckeIoDsbISCzJ2P3iSrPl8FCDga:1xYevW:hu_mNzhVbjaPSyvSAKLYbydHrDUtAl5cIBYbigYDwAE	2026-12-16 07:38:54.74463+00
ofa6q69cscjo2qu1cvulcrw930f8h7nu	.eJxVjEEOwiAQRe_C2hCGdqC4dO8ZyNAZpWogKe3KeHfbpAvd_vfef6tI65Lj2mSOE6uzsqBOv2Oi8SllJ_ygcq96rGWZp6R3RR-06WtleV0O9-8gU8tb7VygkJCFE4qgGYCkN9bwwAiASETCfnMcB4MePNzQjKlDCh2h7dXnCxSWN_0:1xa8e3:KSd-SfvcRiIIHBLn-3iwFv1K7h48ZnKcy03Azij-TCQ	2026-12-20 09:34:59.989084+00
5bsdpmm2ajsz6z58344nz7ug70r2n9uf	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xYnc9:K64iKyvexnQBZhH21zd-LTjVsSslusIxOi-7mkWSGdc	2026-12-16 16:55:29.661154+00
gzwggb75h1kq3wh1al8640gj5kv179hy	.eJxVjMsOwiAQRf-FtSEwvF269xsIDINUDU1KuzL-uzbpQrf3nHNfLKZtbXEbtMSpsDOTgp1-x5zwQX0n5Z76beY493WZMt8VftDBr3Oh5-Vw_w5aGu1bO29JJxC2ONLeqAzKAyrnMWjlZMrVQSAVjA5W-FwAUdpaa5FoDUJg7w_kSDeN:1xa92i:ug0rfaF-x4ovp4fbUDfINg3l7mWEK71NAqCk2TsvVw4	2026-12-20 10:00:28.888684+00
sww0zmib4st4ti7n1fizsffl42qdspiy	.eJxVjMsOwiAQRf-FtSEwvF269xsIDINUDU1KuzL-uzbpQrf3nHNfLKZtbXEbtMSpsDOTgp1-x5zwQX0n5Z76beY493WZMt8VftDBr3Oh5-Vw_w5aGu1bO29JJxC2ONLeqAzKAyrnMWjlZMrVQSAVjA5W-FwAUdpaa5FoDUJg7w_kSDeN:1xa92k:dhPlq6pF8hJY4SkO6ArbkgbfIKZfHzk7CLj9TPwcJPo	2026-12-20 10:00:30.277955+00
k1zmm9xgovjsxywj7kpm0dg4q9cx26ix	.eJxVjEEOwiAQRe_C2hAZhIJL9z0DmYFBqgaS0q6Md7dNutDtf-_9twi4LiWsnecwJXEVoMXpdySMT647SQ-s9yZjq8s8kdwVedAux5b4dTvcv4OCvWx1jo4tGfCcIwwGUiYgCwNcHCujrTLJIEXizWPlHSnPiD5rYpPOqMTnCyiKOSg:1xaFW1:G7ByoLllDt8FF36AxjXwwHctmzV6isXHKIjbmwpbxNI	2026-12-20 16:55:09.740135+00
9nlp9pa63u32rvh6v7xjirpdi7191ce8	.eJxVjDsOwyAQRO9CHSHYFRhSps8ZrF0WgpMIS_5UVu4eW3KRTDnvzWyqp3Wp_TrnqR9EXZU16vJbMqVXbgeRJ7XHqNPYlmlgfSj6pLO-j5Lft9P9O6g0130NjD6IYESyAQLl4NCwoVI6h4WNQQEHyckeIoDsbISCzJ2P3iSrPl8FCDga:1xXFli:2nYYf5vUkgCGfL-o43QJrs-mkLeT1eixv4zlXgftwt4	2026-12-12 10:34:58.678294+00
1v3p1tpctzwyej8jyyys2zscnpmrfd4g	.eJxVjDEKwzAMAP-iuRhbwomdsXvfECTLrtOWBOJkKv17CWRo17vj3jDyvtVxb3kdJ4UBnIXLLxROzzwfRh883xeTlnlbJzFHYk7bzG3R_Lqe7d-gcqswAAp1QZUisQsYOAdPViyX0nsqYi0pekxeVZUZMXsXsZBI38XOJgefLwUIOBo:1xZ5p5:ca47GEFKPl3Ieg4vq07tf4uJ7gwPRWNbYz0u6DxKM_Q	2026-12-17 12:22:03.790223+00
7vopbeov9mt9r8s0j7eh1lqatptw4htd	.eJxVjDEKwzAMAP-iuRhbwomdsXvfECTLrtOWBOJkKv17CWRo17vj3jDyvtVxb3kdJ4UBnIXLLxROzzwfRh883xeTlnlbJzFHYk7bzG3R_Lqe7d-gcqswAAp1QZUisQsYOAdPViyX0nsqYi0pekxeVZUZMXsXsZBI38XOJgefLwUIOBo:1xXyJz:WhK3IMb7uJBxzEpXHgzhkzqR6kbP79vdT9F3pcNvSuk	2026-12-14 10:09:19.594453+00
wzyahl8ko3msn1lhbrw9yonpoqx5iu0f	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xZ6FF:KthH_IxVyYy76VY6SeLnuaI_h0F87j3IXX3yIZfl5d4	2026-12-17 12:49:05.657907+00
9gcw0ldv0e66ko08exwgwcgcsete7x8r	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xZ6FT:Cd0otAAdvqNVoSmW87UM41IDUGSXEAH7TzdeIi7Bleg	2026-12-17 12:49:19.421274+00
lk5aoq2pdg88dyye041bcv15cj517zb0	.eJxVjLsOwjAMAP_FM4qStLacjux8Q-XEhhRQK_UxVfw7qtQB1rvT7dDLttZ-W2zuB4UOAlx-WZbysvEQ-pTxMbkyjes8ZHck7rSLu01q7-vZ_g2qLBU6QPVGHMwHEjJGZsnIhBhV76FJhTGYb1BIMZFPGtUTI0tqoxq28PkCx3E2-Q:1xZ6Jh:uW3Jg4lKWtDYxYotTZm-nWSPf1T33PjDLfPpx9dvrjc	2026-12-17 12:53:41.231375+00
9syvje00mswj75hn44on2hm2tss0s2yq	.eJxVjEEOwiAQRe_C2hCGdqC4dO8ZyNAZpWogKe3KeHfbpAvd_vfef6tI65Lj2mSOE6uzsqBOv2Oi8SllJ_ygcq96rGWZp6R3RR-06WtleV0O9-8gU8tb7VygkJCFE4qgGYCkN9bwwAiASETCfnMcB4MePNzQjKlDCh2h7dXnCxSWN_0:1xaFW9:1Fgb8EOUYZb1ij-WQxmnpY4mcGRmCM079OJlnFkTV2k	2026-12-20 16:55:17.01636+00
\.


--
-- Data for Name: identity_site; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.identity_site (id, created_at, updated_at, public_id, code, name, timezone, is_active, tenant_id) FROM stdin;
1	2026-12-06 09:25:28.408083+00	2026-12-06 09:25:28.408083+00	6b9f6cb6-abbd-4e40-afbd-2dbe70292395	laguna	Laguna Site	Asia/Manila	t	1
\.


--
-- Data for Name: identity_userprofile; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.identity_userprofile (id, created_at, updated_at, public_id, employee_id, department, phone, site_id, tenant_id, user_id) FROM stdin;
1	2026-12-06 09:25:41.580874+00	2026-12-06 17:13:45.533505+00	59d57a81-6b07-4b05-992f-1026297cb7be		System Administrator		1	1	20
2	2026-12-06 09:25:45.200228+00	2026-12-06 17:13:46.87305+00	d06cae35-4dc4-41b5-a60c-a6b7162fcbee		Requestor		1	1	21
9	2026-12-06 16:57:33.86882+00	2026-12-06 17:13:48.163917+00	4024dfa9-14f7-44c4-b6bb-2da4ed3b6191		Procurement Specialist		1	1	27
3	2026-12-06 09:25:47.192703+00	2026-12-06 17:13:49.491976+00	d0405224-185e-4c0d-9553-2ff2d85dc2fe		ODM Reviewer		1	1	22
4	2026-12-06 09:25:49.169994+00	2026-12-06 17:13:50.864987+00	022390b0-178a-4704-ad4c-ae94a7f5fdd1		Site Lead		1	1	23
5	2026-12-06 09:25:51.1512+00	2026-12-06 17:13:52.236108+00	c3c223e2-f351-4e7a-afb7-9744189ce351		Strategic Lead		1	1	24
6	2026-12-06 09:25:53.395544+00	2026-12-06 17:13:53.543319+00	804ca246-41b1-41b6-bc57-0df696c524cc		Finance		1	1	25
7	2026-12-06 09:25:55.210143+00	2026-12-06 17:13:54.867038+00	e1ba0e77-7328-4581-9aaf-f1917107c476		Storekeeper		1	1	26
10	2026-12-06 17:13:55.413694+00	2026-12-06 17:13:56.797004+00	837b1f0b-d15d-4077-afac-88b965bda7d4		Stockroom Lead		1	1	28
\.


--
-- Data for Name: integrations_outboxevent; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.integrations_outboxevent (id, created_at, updated_at, public_id, aggregate_type, aggregate_id, event_type, payload, status, attempts, next_attempt_at, last_error, published_at, tenant_id) FROM stdin;
\.


--
-- Data for Name: inventory_warehouse; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.inventory_warehouse (id, created_at, updated_at, public_id, code, name, is_active, site_id, tenant_id) FROM stdin;
1	2026-12-06 17:00:29.982735+00	2026-12-06 17:00:29.982735+00	85b59709-7d94-4141-8a3d-871a5f920c30	laguna-wh	Laguna Warehouse	t	1	1
\.


--
-- Data for Name: inventory_stockbalance; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.inventory_stockbalance (id, created_at, updated_at, public_id, quantity_on_hand, quantity_reserved, last_movement_at, material_id, tenant_id, warehouse_id) FROM stdin;
\.


--
-- Data for Name: inventory_stockmovement; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.inventory_stockmovement (id, created_at, updated_at, public_id, movement_type, quantity, unit_cost, reference, note, source_type, source_id, created_by_id, material_id, tenant_id, warehouse_id) FROM stdin;
\.


--
-- Data for Name: requisitions_requisition; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.requisitions_requisition (id, created_at, updated_at, public_id, reference, department, justification, priority, status, needed_by, submitted_at, decided_at, decision_note, requester_id, site_id, tenant_id, approval_bypassed, is_urgent, urgency_source) FROM stdin;
\.


--
-- Data for Name: sourcing_rfq; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.sourcing_rfq (id, created_at, updated_at, public_id, reference, status, issued_at, due_at, notes, buyer_id, created_by_id, requisition_id, tenant_id) FROM stdin;
\.


--
-- Data for Name: sourcing_quotation; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.sourcing_quotation (id, created_at, updated_at, public_id, reference, currency, valid_until, total_amount, status, source, received_at, notes, created_by_id, supplier_id, tenant_id, rfq_id) FROM stdin;
\.


--
-- Data for Name: sourcing_award; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.sourcing_award (id, created_at, updated_at, public_id, awarded_at, rationale, status, awarded_by_id, tenant_id, quotation_id, rfq_id) FROM stdin;
\.


--
-- Data for Name: purchasing_purchaseorder; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.purchasing_purchaseorder (id, created_at, updated_at, public_id, reference, status, currency, subtotal, tax_total, total, payment_terms, expected_delivery_date, notes, approved_at, sent_at, supplier_acknowledged_at, award_id, created_by_id, requisition_id, site_id, supplier_id, tenant_id) FROM stdin;
\.


--
-- Data for Name: purchasing_poapproval; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.purchasing_poapproval (id, step, role_name, status, note, decided_at, approver_id, purchase_order_id) FROM stdin;
\.


--
-- Data for Name: requisitions_requisitionline; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.requisitions_requisitionline (id, line_no, description, quantity, unit, estimated_unit_price, material_id, requisition_id, item_type, specification) FROM stdin;
\.


--
-- Data for Name: purchasing_purchaseorderline; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.purchasing_purchaseorderline (id, line_no, description, quantity, unit, unit_price, line_total, received_quantity, material_id, purchase_order_id, requisition_line_id) FROM stdin;
\.


--
-- Data for Name: receiving_delivery; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.receiving_delivery (id, created_at, updated_at, public_id, reference, status, received_at, inspected_at, notes, created_by_id, purchase_order_id, site_id, supplier_id, tenant_id, warehouse_id) FROM stdin;
\.


--
-- Data for Name: receiving_deliveryline; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.receiving_deliveryline (id, quantity_expected, quantity_received, quantity_accepted, quantity_rejected, disposition, notes, delivery_id, purchase_order_line_id) FROM stdin;
\.


--
-- Data for Name: receiving_inspection; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.receiving_inspection (id, created_at, updated_at, public_id, result, inspected_at, notes, delivery_line_id, inspector_id) FROM stdin;
\.


--
-- Data for Name: receiving_nonconformance; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.receiving_nonconformance (id, created_at, updated_at, public_id, reason, status, resolution, resolved_at, created_by_id, delivery_line_id, tenant_id) FROM stdin;
\.


--
-- Data for Name: requisitions_requisitionevent; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.requisitions_requisitionevent (id, action, from_status, to_status, note, created_at, actor_id, requisition_id) FROM stdin;
\.


--
-- Data for Name: sourcing_quotationline; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.sourcing_quotationline (id, quantity, unit_price, lead_time_days, warranty, is_compliant, notes, quotation_id, requisition_line_id) FROM stdin;
\.


--
-- Data for Name: workflow_workflowtask; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.workflow_workflowtask (id, created_at, updated_at, public_id, entity_type, entity_id, task_type, title, status, priority, role_name, due_at, claimed_at, completed_at, payload, owner_id, tenant_id) FROM stdin;
5	2026-12-06 16:54:35.523957+00	2026-12-06 16:54:36.048962+00	ab565ae3-1582-4f61-b063-753c71839171	requisition	7	requisition_review	Review REQ-2026-9448E8	done	normal	procurement-odm	2026-12-31 23:59:59.999999+00	\N	2026-12-06 16:54:35.980713+00	{"public_id": "6854170d-3cba-4d5c-ae9a-9e4d0372f940", "reference": "REQ-2026-9448E8"}	22	1
\.


--
-- Data for Name: auth_providers; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.auth_providers (id, code, name, is_active, created_at) FROM stdin;
1	local	Local password	t	2026-12-06 19:14:28.618917+00
2	microsoft	Microsoft Entra ID	t	2026-12-06 19:14:28.618917+00
3	google	Google Workspace	t	2026-12-06 19:14:28.618917+00
4	okta	Okta	t	2026-12-06 19:14:28.618917+00
5	saml	Generic SAML	t	2026-12-06 19:14:28.618917+00
\.


--
-- Data for Name: departments; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.departments (id, code, name, parent_id, is_active, created_at, updated_at) FROM stdin;
1	engineering	Engineering	\N	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
2	it	Information Technology	\N	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
3	finance	Finance	\N	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
4	compliance	Compliance	2	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
5	support	Customer Support	2	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
\.


--
-- Data for Name: notification_channels; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.notification_channels (id, code, name, is_active) FROM stdin;
1	email	Email	t
2	sms	SMS	t
3	push	Push notification	t
4	in_app	In-app	t
\.


--
-- Data for Name: notification_types; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.notification_types (id, code, name, is_active) FROM stdin;
1	security_alert	Security alert	t
2	approval_request	Approval request	t
3	weekly_digest	Weekly digest	t
4	system_maintenance	System maintenance	t
5	role_change	Role change	t
\.


--
-- Data for Name: permissions; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.permissions (id, code, name, description, created_at) FROM stdin;
1	users.read	Read users	View user directory and profiles.	2026-12-06 19:14:28.618917+00
2	users.write	Write users	Create and update user records.	2026-12-06 19:14:28.618917+00
3	users.delete	Delete users	Deactivate or delete user records.	2026-12-06 19:14:28.618917+00
4	users.roles.manage	Manage roles	Assign and revoke roles.	2026-12-06 19:14:28.618917+00
5	audit.read	Read audit log	View immutable audit events.	2026-12-06 19:14:28.618917+00
6	settings.manage	Manage settings	Change profile and workspace settings.	2026-12-06 19:14:28.618917+00
7	reports.view	View reports	View operational reports.	2026-12-06 19:14:28.618917+00
8	tickets.manage	Manage tickets	Handle support tickets.	2026-12-06 19:14:28.618917+00
9	billing.view	View billing	View billing and invoices.	2026-12-06 19:14:28.618917+00
\.


--
-- Data for Name: roles; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.roles (id, code, name, description, is_system, created_at, updated_at) FROM stdin;
1	standard_user	Standard User	Regular workspace user.	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
2	manager	Manager	Team manager with reporting access.	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
3	admin	Administrator	Full user and access administration.	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
4	auditor	Auditor	Read-only compliance and audit access.	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
5	support	Support Agent	User support and ticket handling.	t	2026-12-06 19:14:28.618917+00	2026-12-06 19:14:28.618917+00
\.


--
-- Data for Name: role_permissions; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.role_permissions (role_id, permission_id, granted_at) FROM stdin;
1	1	2026-12-06 19:14:28.618917+00
2	1	2026-12-06 19:14:28.618917+00
3	1	2026-12-06 19:14:28.618917+00
4	1	2026-12-06 19:14:28.618917+00
5	1	2026-12-06 19:14:28.618917+00
3	2	2026-12-06 19:14:28.618917+00
3	3	2026-12-06 19:14:28.618917+00
3	4	2026-12-06 19:14:28.618917+00
3	5	2026-12-06 19:14:28.618917+00
4	5	2026-12-06 19:14:28.618917+00
1	6	2026-12-06 19:14:28.618917+00
2	6	2026-12-06 19:14:28.618917+00
3	6	2026-12-06 19:14:28.618917+00
5	6	2026-12-06 19:14:28.618917+00
1	7	2026-12-06 19:14:28.618917+00
2	7	2026-12-06 19:14:28.618917+00
3	7	2026-12-06 19:14:28.618917+00
4	7	2026-12-06 19:14:28.618917+00
2	8	2026-12-06 19:14:28.618917+00
3	8	2026-12-06 19:14:28.618917+00
5	8	2026-12-06 19:14:28.618917+00
3	9	2026-12-06 19:14:28.618917+00
\.


--
-- Data for Name: users; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.users (id, public_id, username, status, created_at, updated_at, deleted_at) FROM stdin;
1	5b5f06b1-6999-4116-9413-cb5e6146e439	SuperUser1	active	2026-11-26 16:37:40.737746+00	2026-12-06 19:15:43.880226+00	\N
20	5ec9fcf2-966b-4b3d-ad68-091cf3b9c6d9	admin	active	2026-12-06 09:25:40.306768+00	2026-12-06 19:15:43.880226+00	\N
21	d0141513-e05c-4f28-a976-8c10fb9c83f1	requester	active	2026-12-06 09:25:44.338093+00	2026-12-06 19:15:43.880226+00	\N
27	5ef1390a-d567-480b-9490-5dc35cc2463b	procurement	active	2026-12-06 16:57:33.299814+00	2026-12-06 19:15:43.880226+00	\N
22	20425a07-b69c-4508-8594-c9e4d41f0e6f	odm	active	2026-12-06 09:25:46.718697+00	2026-12-06 19:15:43.880226+00	\N
23	014be6e4-c75e-43e3-a55b-a71463f49436	sitelead	active	2026-12-06 09:25:48.586681+00	2026-12-06 19:15:43.880226+00	\N
24	6925e898-5f8f-48f3-8369-2f0f5cd9601d	strategiclead	active	2026-12-06 09:25:50.691855+00	2026-12-06 19:15:43.880226+00	\N
25	d6efa198-8ee1-4cda-8293-a99f2f7f1b9d	finance	active	2026-12-06 09:25:52.969844+00	2026-12-06 19:15:43.880226+00	\N
26	13076b46-446c-484f-96f7-821470e80dcd	store	active	2026-12-06 09:25:54.778578+00	2026-12-06 19:15:43.880226+00	\N
28	3ad59a78-497b-497b-8dab-43a344f6cb9f	stockroomlead	active	2026-12-06 17:13:55.002893+00	2026-12-06 19:15:43.880226+00	\N
\.


--
-- Data for Name: user_addresses; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_addresses (id, user_id, address_type, line1, line2, city, region, postal_code, country_code, is_primary, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_audit_log; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_audit_log (id, actor_user_id, target_user_id, action, before_data, after_data, ip, created_at) FROM stdin;
\.


--
-- Data for Name: user_auth; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_auth (user_id, password_hash, password_algo, password_updated_at, must_change_password, failed_login_attempts, locked_until, last_login_at, last_login_ip, last_login_user_agent, mfa_required, email_verified_at, phone_verified_at, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_emails; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_emails (id, user_id, email, is_primary, is_verified, verified_at, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_identities; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_identities (id, user_id, provider_id, subject, email, created_at, last_used_at) FROM stdin;
\.


--
-- Data for Name: user_login_history; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_login_history (id, user_id, login_at, success, failure_reason, ip, user_agent, mfa_used, session_id) FROM stdin;
\.


--
-- Data for Name: user_mfa_methods; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_mfa_methods (id, user_id, method, secret_reference, is_primary, enrolled_at, verified_at, disabled_at, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_migration_map; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_migration_map (legacy_system, legacy_user_id, user_id, migrated_at, notes) FROM stdin;
\.


--
-- Data for Name: user_notification_preferences; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_notification_preferences (user_id, notification_type_id, channel_id, enabled, updated_at) FROM stdin;
\.


--
-- Data for Name: user_password_history; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_password_history (id, user_id, password_hash, password_algo, changed_at, changed_by_user_id, reason) FROM stdin;
\.


--
-- Data for Name: user_phones; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_phones (id, user_id, phone_e164, country_code, is_primary, is_verified, verified_at, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_preferences; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_preferences (user_id, locale, timezone, theme, date_format, time_format, week_starts_on, currency, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_profiles; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_profiles (user_id, first_name, middle_name, last_name, display_name, preferred_name, pronouns, job_title, department_id, manager_id, employee_number, hire_date, bio, avatar_url, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: user_roles; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_roles (user_id, role_id, granted_by_user_id, granted_at, expires_at) FROM stdin;
\.


--
-- Data for Name: user_sessions; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_sessions (id, user_id, created_at, last_seen_at, expires_at, revoked_at, ip, user_agent) FROM stdin;
\.


--
-- Data for Name: user_settings; Type: TABLE DATA; Schema: user_mgmt; Owner: -
--

COPY user_mgmt.user_settings (user_id, setting_key, setting_value, value_type, updated_at) FROM stdin;
\.


--
-- Name: audit_auditevent_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.audit_auditevent_id_seq', 18, true);


--
-- Name: auth_group_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_group_id_seq', 15, true);


--
-- Name: auth_group_permissions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_group_permissions_id_seq', 1, false);


--
-- Name: auth_permission_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_permission_id_seq', 284, true);


--
-- Name: auth_user_groups_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_user_groups_id_seq', 113, true);


--
-- Name: auth_user_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_user_id_seq', 28, true);


--
-- Name: auth_user_user_permissions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_user_user_permissions_id_seq', 16, true);


--
-- Name: catalog_material_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.catalog_material_id_seq', 2, true);


--
-- Name: catalog_supplier_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.catalog_supplier_id_seq', 1, true);


--
-- Name: correspondence_aifeedback_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_aifeedback_id_seq', 1, false);


--
-- Name: correspondence_aigeneration_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_aigeneration_id_seq', 8, true);


--
-- Name: correspondence_aireview_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_aireview_id_seq', 8, true);


--
-- Name: correspondence_aiusagedaily_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_aiusagedaily_id_seq', 1, true);


--
-- Name: correspondence_correspondence_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_correspondence_id_seq', 6, true);


--
-- Name: correspondence_correspondenceevent_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_correspondenceevent_id_seq', 12, true);


--
-- Name: correspondence_correspondencerecipient_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_correspondencerecipient_id_seq', 5, true);


--
-- Name: correspondence_correspondenceversion_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_correspondenceversion_id_seq', 6, true);


--
-- Name: correspondence_messagetemplate_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_messagetemplate_id_seq', 5, true);


--
-- Name: correspondence_supplieralias_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.correspondence_supplieralias_id_seq', 1, true);


--
-- Name: django_admin_log_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.django_admin_log_id_seq', 44, true);


--
-- Name: django_content_type_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.django_content_type_id_seq', 71, true);


--
-- Name: django_migrations_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.django_migrations_id_seq', 50, true);


--
-- Name: identity_site_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.identity_site_id_seq', 1, true);


--
-- Name: identity_tenant_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.identity_tenant_id_seq', 1, true);


--
-- Name: identity_userprofile_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.identity_userprofile_id_seq', 10, true);


--
-- Name: integrations_outboxevent_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.integrations_outboxevent_id_seq', 1, true);


--
-- Name: inventory_stockbalance_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.inventory_stockbalance_id_seq', 1, false);


--
-- Name: inventory_stockmovement_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.inventory_stockmovement_id_seq', 1, false);


--
-- Name: inventory_warehouse_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.inventory_warehouse_id_seq', 1, true);


--
-- Name: purchasing_poapproval_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.purchasing_poapproval_id_seq', 2, true);


--
-- Name: purchasing_purchaseorder_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.purchasing_purchaseorder_id_seq', 1, true);


--
-- Name: purchasing_purchaseorderline_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.purchasing_purchaseorderline_id_seq', 1, true);


--
-- Name: receiving_delivery_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.receiving_delivery_id_seq', 1, false);


--
-- Name: receiving_deliveryline_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.receiving_deliveryline_id_seq', 1, false);


--
-- Name: receiving_inspection_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.receiving_inspection_id_seq', 1, false);


--
-- Name: receiving_nonconformance_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.receiving_nonconformance_id_seq', 1, false);


--
-- Name: requisitions_requisition_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.requisitions_requisition_id_seq', 7, true);


--
-- Name: requisitions_requisitionevent_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.requisitions_requisitionevent_id_seq', 11, true);


--
-- Name: requisitions_requisitionline_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.requisitions_requisitionline_id_seq', 7, true);


--
-- Name: sourcing_award_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.sourcing_award_id_seq', 1, true);


--
-- Name: sourcing_quotation_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.sourcing_quotation_id_seq', 1, true);


--
-- Name: sourcing_quotationline_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.sourcing_quotationline_id_seq', 1, true);


--
-- Name: sourcing_rfq_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.sourcing_rfq_id_seq', 1, true);


--
-- Name: workflow_workflowtask_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.workflow_workflowtask_id_seq', 8, true);


--
-- Name: auth_providers_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.auth_providers_id_seq', 5, true);


--
-- Name: departments_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.departments_id_seq', 5, true);


--
-- Name: notification_channels_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.notification_channels_id_seq', 4, true);


--
-- Name: notification_types_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.notification_types_id_seq', 5, true);


--
-- Name: permissions_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.permissions_id_seq', 9, true);


--
-- Name: roles_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.roles_id_seq', 5, true);


--
-- Name: user_addresses_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_addresses_id_seq', 1, false);


--
-- Name: user_audit_log_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_audit_log_id_seq', 1, false);


--
-- Name: user_emails_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_emails_id_seq', 1, false);


--
-- Name: user_identities_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_identities_id_seq', 1, false);


--
-- Name: user_login_history_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_login_history_id_seq', 1, false);


--
-- Name: user_mfa_methods_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_mfa_methods_id_seq', 1, false);


--
-- Name: user_password_history_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_password_history_id_seq', 1, false);


--
-- Name: user_phones_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.user_phones_id_seq', 1, false);


--
-- Name: users_id_seq; Type: SEQUENCE SET; Schema: user_mgmt; Owner: -
--

SELECT pg_catalog.setval('user_mgmt.users_id_seq', 28, true);


--
-- PostgreSQL database dump complete
--

\unrestrict 9caftosQB3ZSYc3qXOhnkSzGC9wyJ7ICE0jQPHfkKH8SRC7gkkApHD31wdZaCDI

